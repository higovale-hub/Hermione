/**
 * Hermione Custom Alexa Skill - Lambda Handler
 *
 * Connects Alexa Custom Skill to Hermione backend for conversational interaction.
 * Users invoke with: "Alexa, fala com a Hermione"
 */

const Alexa = require('ask-sdk-core');
const axios = require('axios');

const BACKEND_URL = process.env.HERMIONE_BACKEND_URL || 'http://localhost:8000/api/v1';
const AXIOS_TIMEOUT = 7000; // 7s timeout (Alexa has 8s limit)

/**
 * Helper: POST to Hermione backend conversation endpoint
 */
async function callBackend(payload) {
    const response = await axios.post(`${BACKEND_URL}/alexa/conversation`, payload, {
        timeout: AXIOS_TIMEOUT,
        headers: { 'Content-Type': 'application/json' },
    });
    return response.data;
}

/**
 * Helper: Extract access token from request envelope
 */
function getAccessToken(handlerInput) {
    try {
        const session = handlerInput.requestEnvelope.session;
        if (session && session.user && session.user.accessToken) {
            return session.user.accessToken;
        }
    } catch (e) {
        // No token available
    }
    return null;
}

/**
 * Helper: Extract person ID from request envelope (Alexa voice profiles)
 */
function getPersonId(handlerInput) {
    try {
        const person = handlerInput.requestEnvelope.context.System.person;
        if (person && person.personId) {
            return person.personId;
        }
    } catch (e) {
        // No person info available
    }
    return null;
}

/**
 * Helper: Extract Alexa Skill ID (applicationId) from request envelope
 */
function getSkillId(handlerInput) {
    try {
        const systemApp = handlerInput.requestEnvelope.context?.System?.application?.applicationId;
        if (systemApp) return systemApp;
        const sessionApp = handlerInput.requestEnvelope.session?.application?.applicationId;
        if (sessionApp) return sessionApp;
    } catch (e) {
        // Fallback to env var
    }
    return process.env.ALEXA_SKILL_ID || null;
}

/**
 * Helper: Get session ID
 */
function getSessionId(handlerInput) {
    try {
        return handlerInput.requestEnvelope.session.sessionId || '';
    } catch (e) {
        return '';
    }
}

// --------------------------------------------------------------------------
// LaunchRequestHandler
// --------------------------------------------------------------------------
const LaunchRequestHandler = {
    canHandle(handlerInput) {
        return Alexa.getRequestType(handlerInput.requestEnvelope) === 'LaunchRequest';
    },
    async handle(handlerInput) {
        try {
            const payload = {
                type: 'LaunchRequest',
                user_id: '',
                session_id: getSessionId(handlerInput),
                locale: 'pt-BR',
                person_id: getPersonId(handlerInput),
                access_token: getAccessToken(handlerInput),
                skill_id: getSkillId(handlerInput),
            };

            const result = await callBackend(payload);
            const speechText = result.response_text || 'Olá! Eu sou a Hermione. Como posso ajudar?';
            const repromptText = result.reprompt || 'Pode falar, estou ouvindo.';

            return handlerInput.responseBuilder
                .speak(`<speak>${speechText}</speak>`)
                .reprompt(`<speak>${repromptText}</speak>`)
                .withShouldEndSession(false)
                .getResponse();
        } catch (error) {
            console.error('LaunchRequest error:', error.message);
            return handlerInput.responseBuilder
                .speak('<speak>Olá! Eu sou a Hermione. Como posso ajudar?</speak>')
                .reprompt('<speak>Pode falar, estou ouvindo.</speak>')
                .withShouldEndSession(false)
                .getResponse();
        }
    },
};

// --------------------------------------------------------------------------
// CatchAllIntentHandler — captures free-form user speech
// --------------------------------------------------------------------------
const CatchAllIntentHandler = {
    canHandle(handlerInput) {
        return (
            Alexa.getRequestType(handlerInput.requestEnvelope) === 'IntentRequest' &&
            Alexa.getIntentName(handlerInput.requestEnvelope) === 'CatchAllIntent'
        );
    },
    async handle(handlerInput) {
        // Extract query from AMAZON.SearchQuery slot
        const slots = handlerInput.requestEnvelope.request.intent.slots || {};
        const querySlot = slots.query;
        const userMessage = querySlot ? (querySlot.value || '') : '';

        if (!userMessage) {
            return handlerInput.responseBuilder
                .speak('<speak>Desculpe, não entendi. Pode repetir?</speak>')
                .reprompt('<speak>O que gostaria de saber?</speak>')
                .withShouldEndSession(false)
                .getResponse();
        }

        try {
            const payload = {
                type: 'IntentRequest',
                user_id: '',
                message: userMessage,
                session_id: getSessionId(handlerInput),
                locale: 'pt-BR',
                person_id: getPersonId(handlerInput),
                access_token: getAccessToken(handlerInput),
                skill_id: getSkillId(handlerInput),
            };

            const result = await callBackend(payload);
            const speechText = result.response_text || 'Desculpe, não consegui processar sua mensagem.';
            const repromptText = result.reprompt || 'Posso ajudar com mais alguma coisa?';
            const shouldEnd = result.should_end_session || false;

            return handlerInput.responseBuilder
                .speak(`<speak>${speechText}</speak>`)
                .reprompt(`<speak>${repromptText}</speak>`)
                .withShouldEndSession(shouldEnd)
                .getResponse();
        } catch (error) {
            console.error('CatchAllIntent error:', error.message);
            const fallback = error.code === 'ECONNABORTED' || error.message.includes('timeout')
                ? 'Desculpe, não consegui me conectar. Tente novamente.'
                : 'Desculpe, ocorreu um erro. Tente novamente.';

            return handlerInput.responseBuilder
                .speak(`<speak>${fallback}</speak>`)
                .reprompt('<speak>O que gostaria de fazer?</speak>')
                .withShouldEndSession(false)
                .getResponse();
        }
    },
};

// --------------------------------------------------------------------------
// HelpIntentHandler
// --------------------------------------------------------------------------
const HelpIntentHandler = {
    canHandle(handlerInput) {
        return (
            Alexa.getRequestType(handlerInput.requestEnvelope) === 'IntentRequest' &&
            Alexa.getIntentName(handlerInput.requestEnvelope) === 'AMAZON.HelpIntent'
        );
    },
    handle(handlerInput) {
        const speakOutput =
            'Você pode me pedir para controlar dispositivos da casa, fazer perguntas, ' +
            'ou simplesmente conversar. Por exemplo, diga: "qual a previsão do tempo?" ' +
            'ou "liga a luz da sala". O que gostaria?';

        return handlerInput.responseBuilder
            .speak(`<speak>${speakOutput}</speak>`)
            .reprompt('<speak>Como posso ajudar?</speak>')
            .withShouldEndSession(false)
            .getResponse();
    },
};

// --------------------------------------------------------------------------
// CancelAndStopIntentHandler
// --------------------------------------------------------------------------
const CancelAndStopIntentHandler = {
    canHandle(handlerInput) {
        return (
            Alexa.getRequestType(handlerInput.requestEnvelope) === 'IntentRequest' &&
            (Alexa.getIntentName(handlerInput.requestEnvelope) === 'AMAZON.CancelIntent' ||
                Alexa.getIntentName(handlerInput.requestEnvelope) === 'AMAZON.StopIntent')
        );
    },
    handle(handlerInput) {
        return handlerInput.responseBuilder
            .speak('<speak>Até logo! Foi bom conversar com você.</speak>')
            .withShouldEndSession(true)
            .getResponse();
    },
};

// --------------------------------------------------------------------------
// SessionEndedRequestHandler
// --------------------------------------------------------------------------
const SessionEndedRequestHandler = {
    canHandle(handlerInput) {
        return Alexa.getRequestType(handlerInput.requestEnvelope) === 'SessionEndedRequest';
    },
    async handle(handlerInput) {
        try {
            const payload = {
                type: 'SessionEndedRequest',
                user_id: '',
                session_id: getSessionId(handlerInput),
                locale: 'pt-BR',
                access_token: getAccessToken(handlerInput),
                skill_id: getSkillId(handlerInput),
            };
            await callBackend(payload);
        } catch (error) {
            console.error('SessionEnded notification error:', error.message);
        }

        return handlerInput.responseBuilder.getResponse();
    },
};

// --------------------------------------------------------------------------
// FallbackIntentHandler — asks user to repeat
// --------------------------------------------------------------------------
const FallbackIntentHandler = {
    canHandle(handlerInput) {
        return (
            Alexa.getRequestType(handlerInput.requestEnvelope) === 'IntentRequest' &&
            Alexa.getIntentName(handlerInput.requestEnvelope) === 'AMAZON.FallbackIntent'
        );
    },
    handle(handlerInput) {
        return handlerInput.responseBuilder
            .speak('<speak>Desculpe, não entendi. Pode falar de novo?</speak>')
            .reprompt('<speak>Estou aqui. O que gostaria de saber?</speak>')
            .withShouldEndSession(false)
            .getResponse();
    },
};

// --------------------------------------------------------------------------
// ErrorHandler
// --------------------------------------------------------------------------
const ErrorHandler = {
    canHandle() {
        return true;
    },
    handle(handlerInput, error) {
        console.error(`Error handled: ${error.message}`, error.stack);
        return handlerInput.responseBuilder
            .speak('<speak>Desculpe, ocorreu um erro inesperado. Tente novamente.</speak>')
            .reprompt('<speak>O que gostaria de fazer?</speak>')
            .withShouldEndSession(false)
            .getResponse();
    },
};

// --------------------------------------------------------------------------
// Lambda Handler Export
// --------------------------------------------------------------------------
exports.handler = Alexa.SkillBuilders.custom()
    .addRequestHandlers(
        LaunchRequestHandler,
        CatchAllIntentHandler,
        HelpIntentHandler,
        CancelAndStopIntentHandler,
        FallbackIntentHandler,
        SessionEndedRequestHandler
    )
    .addErrorHandlers(ErrorHandler)
    .lambda();
