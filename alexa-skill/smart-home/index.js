/**
 * Hermione Smart Home Alexa Skill - Lambda Handler
 *
 * Plain Lambda handler (no ASK SDK) for Alexa Smart Home directives.
 * Routes Discovery, PowerController, BrightnessController, and ReportState
 * directives to the Hermione backend.
 */

const axios = require('axios');
const { v4: uuidv4 } = require('uuid');

const BACKEND_URL = process.env.HERMIONE_BACKEND_URL || 'http://localhost:8000/api/v1';
const ALEXA_SKILL_ID = process.env.ALEXA_SKILL_ID || '';
const AXIOS_TIMEOUT = 5000; // 5s timeout for Smart Home

/**
 * Extract OAuth/Account Linking bearer token from an Alexa Smart Home directive
 */
function getAccessToken(directive) {
    return (
        directive?.endpoint?.scope?.token ||
        directive?.payload?.scope?.token ||
        directive?.payload?.grantee?.token ||
        null
    );
}

/**
 * Generate a unique message ID (UUID v4 fallback if uuid not available)
 */
function generateMessageId() {
    // Simple UUID v4 generator fallback
    return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function (c) {
        const r = (Math.random() * 16) | 0;
        const v = c === 'x' ? r : (r & 0x3) | 0x8;
        return v.toString(16);
    });
}

/**
 * Create Alexa error response
 */
function createErrorResponse(type, message, correlationToken) {
    return {
        event: {
            header: {
                namespace: 'Alexa',
                name: 'ErrorResponse',
                payloadVersion: '3',
                messageId: generateMessageId(),
                correlationToken: correlationToken || '',
            },
            endpoint: {},
            payload: {
                type: type,
                message: message,
            },
        },
    };
}

/**
 * Handle Alexa.Discovery directive
 */
async function handleDiscovery(directive) {
    try {
        const response = await axios.post(
            `${BACKEND_URL}/alexa/smarthome/discovery`,
            {
                access_token: getAccessToken(directive),
                skill_id: ALEXA_SKILL_ID || null,
            },
            { timeout: AXIOS_TIMEOUT }
        );

        const endpoints = response.data.endpoints || [];

        return {
            event: {
                header: {
                    namespace: 'Alexa.Discovery',
                    name: 'Discover.Response',
                    payloadVersion: '3',
                    messageId: generateMessageId(),
                },
                payload: {
                    endpoints: endpoints,
                },
            },
        };
    } catch (error) {
        console.error('Discovery error:', error.message);
        return {
            event: {
                header: {
                    namespace: 'Alexa.Discovery',
                    name: 'Discover.Response',
                    payloadVersion: '3',
                    messageId: generateMessageId(),
                },
                payload: {
                    endpoints: [],
                },
            },
        };
    }
}

/**
 * Handle Alexa.PowerController directives (TurnOn / TurnOff)
 */
async function handlePowerController(directive) {
    const header = directive.header;
    const endpoint = directive.endpoint;
    const correlationToken = header.correlationToken || '';
    const endpointId = endpoint.endpointId;
    const directiveName = header.name; // "TurnOn" or "TurnOff"

    const action = directiveName === 'TurnOn' ? 'turn_on' : 'turn_off';

    try {
        const response = await axios.post(
            `${BACKEND_URL}/alexa/smarthome/control`,
            {
                device_id: endpointId,
                action: action,
                params: {},
                directive_type: directiveName,
                access_token: getAccessToken(directive),
                skill_id: ALEXA_SKILL_ID || null,
            },
            { timeout: AXIOS_TIMEOUT }
        );

        const result = response.data;

        if (result.success) {
            return {
                context: {
                    properties: [
                        {
                            namespace: 'Alexa.PowerController',
                            name: 'powerState',
                            value: action === 'turn_on' ? 'ON' : 'OFF',
                            timeOfSample: new Date().toISOString(),
                            uncertaintyInMilliseconds: 500,
                        },
                    ],
                },
                event: {
                    header: {
                        namespace: 'Alexa',
                        name: 'Response',
                        payloadVersion: '3',
                        messageId: generateMessageId(),
                        correlationToken: correlationToken,
                    },
                    endpoint: {
                        endpointId: endpointId,
                    },
                    payload: {},
                },
            };
        } else {
            const errorType = result.payload && result.payload.error_type
                ? result.payload.error_type
                : 'ENDPOINT_UNREACHABLE';
            return createErrorResponse(errorType, result.payload.message || 'Command failed', correlationToken);
        }
    } catch (error) {
        console.error('PowerController error:', error.message);
        const errorType = error.code === 'ECONNABORTED' ? 'ENDPOINT_UNREACHABLE' : 'INTERNAL_ERROR';
        return createErrorResponse(errorType, error.message, correlationToken);
    }
}

/**
 * Handle Alexa.BrightnessController directives (SetBrightness)
 */
async function handleBrightnessController(directive) {
    const header = directive.header;
    const endpoint = directive.endpoint;
    const correlationToken = header.correlationToken || '';
    const endpointId = endpoint.endpointId;
    const brightness = directive.payload && directive.payload.brightness !== undefined
        ? directive.payload.brightness
        : 100;

    try {
        const response = await axios.post(
            `${BACKEND_URL}/alexa/smarthome/control`,
            {
                device_id: endpointId,
                action: 'set_brightness',
                params: { brightness: brightness },
                directive_type: 'SetBrightness',
                access_token: getAccessToken(directive),
                skill_id: ALEXA_SKILL_ID || null,
            },
            { timeout: AXIOS_TIMEOUT }
        );

        const result = response.data;

        if (result.success) {
            return {
                context: {
                    properties: [
                        {
                            namespace: 'Alexa.BrightnessController',
                            name: 'brightness',
                            value: brightness,
                            timeOfSample: new Date().toISOString(),
                            uncertaintyInMilliseconds: 500,
                        },
                    ],
                },
                event: {
                    header: {
                        namespace: 'Alexa',
                        name: 'Response',
                        payloadVersion: '3',
                        messageId: generateMessageId(),
                        correlationToken: correlationToken,
                    },
                    endpoint: {
                        endpointId: endpointId,
                    },
                    payload: {},
                },
            };
        } else {
            const errorType = result.payload && result.payload.error_type
                ? result.payload.error_type
                : 'ENDPOINT_UNREACHABLE';
            return createErrorResponse(errorType, result.payload.message || 'Command failed', correlationToken);
        }
    } catch (error) {
        console.error('BrightnessController error:', error.message);
        const errorType = error.code === 'ECONNABORTED' ? 'ENDPOINT_UNREACHABLE' : 'INTERNAL_ERROR';
        return createErrorResponse(errorType, error.message, correlationToken);
    }
}

/**
 * Handle Alexa ReportState directive
 */
async function handleReportState(directive) {
    const header = directive.header;
    const endpoint = directive.endpoint;
    const correlationToken = header.correlationToken || '';
    const endpointId = endpoint.endpointId;

    try {
        const response = await axios.post(
            `${BACKEND_URL}/alexa/smarthome/state`,
            {
                device_id: endpointId,
                access_token: getAccessToken(directive),
                skill_id: ALEXA_SKILL_ID || null,
            },
            { timeout: AXIOS_TIMEOUT }
        );

        const stateReport = response.data;

        // The backend returns a properly formatted StateReport
        // Add correlationToken and messageId
        if (stateReport.event && stateReport.event.header) {
            stateReport.event.header.messageId = generateMessageId();
            stateReport.event.header.correlationToken = correlationToken;
        }
        if (stateReport.event && stateReport.event.endpoint) {
            stateReport.event.endpoint.endpointId = endpointId;
        }

        return stateReport;
    } catch (error) {
        console.error('ReportState error:', error.message);
        if (error.response && error.response.status === 404) {
            return createErrorResponse('ENDPOINT_UNREACHABLE', `Device ${endpointId} not found`, correlationToken);
        }
        const errorType = error.code === 'ECONNABORTED' ? 'ENDPOINT_UNREACHABLE' : 'INTERNAL_ERROR';
        return createErrorResponse(errorType, error.message, correlationToken);
    }
}

/**
 * Main Lambda handler — routes by directive namespace
 */
exports.handler = async function (event, context) {
    console.log('Smart Home event received:', JSON.stringify(event, null, 2));

    const directive = event.directive;

    if (!directive || !directive.header) {
        console.error('Invalid directive format');
        return createErrorResponse('INTERNAL_ERROR', 'Invalid directive format', '');
    }

    const namespace = directive.header.namespace;
    const name = directive.header.name;

    try {
        // Route by namespace
        switch (namespace) {
            case 'Alexa.Discovery':
                return await handleDiscovery(directive);

            case 'Alexa.PowerController':
                return await handlePowerController(directive);

            case 'Alexa.BrightnessController':
                return await handleBrightnessController(directive);

            case 'Alexa':
                // ReportState is under "Alexa" namespace with name "ReportState"
                if (name === 'ReportState') {
                    return await handleReportState(directive);
                }
                // AcceptGrant for account linking
                if (name === 'AcceptGrant') {
                    return {
                        event: {
                            header: {
                                namespace: 'Alexa.Authorization',
                                name: 'AcceptGrant.Response',
                                payloadVersion: '3',
                                messageId: generateMessageId(),
                            },
                            payload: {},
                        },
                    };
                }
                return createErrorResponse(
                    'INTERNAL_ERROR',
                    `Unsupported directive: ${namespace}.${name}`,
                    directive.header.correlationToken || ''
                );

            default:
                console.warn(`Unsupported namespace: ${namespace}`);
                return createErrorResponse(
                    'INTERNAL_ERROR',
                    `Unsupported namespace: ${namespace}`,
                    directive.header.correlationToken || ''
                );
        }
    } catch (error) {
        console.error('Unhandled error:', error);
        return createErrorResponse(
            'INTERNAL_ERROR',
            'Unexpected error occurred',
            directive.header.correlationToken || ''
        );
    }
};
