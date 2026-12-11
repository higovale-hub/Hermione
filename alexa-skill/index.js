/**
 * Hermione Alexa Skill - Lambda Handler
 * 
 * Conecta a Alexa com o backend da Hermione para processamento
 * de comandos de voz e controle de casa inteligente.
 */

const Alexa = require('ask-sdk-core');
const axios = require('axios');

const HERMIONE_API_URL = process.env.HERMIONE_API_URL || 'http://localhost:8000/api/v1';

// Launch Request Handler
const LaunchRequestHandler = {
    canHandle(handlerInput) {
        return Alexa.getRequestType(handlerInput.requestEnvelope) === 'LaunchRequest';
    },
    handle(handlerInput) {
        const speakOutput = 'Olá! Eu sou a Hermione. Como posso ajudar?';
        return handlerInput.responseBuilder
            .speak(speakOutput)
            .reprompt(speakOutput)
            .getResponse();
    }
};

// Generic Message Intent - Routes to Hermione backend
const HermioneMessageIntentHandler = {
    canHandle(handlerInput) {
        return Alexa.getRequestType(handlerInput.requestEnvelope) === 'IntentRequest'
            && Alexa.getIntentName(handlerInput.requestEnvelope) === 'HermioneMessageIntent';
    },
    async handle(handlerInput) {
        const userMessage = Alexa.getSlotValue(handlerInput.requestEnvelope, 'message');
        
        try {
            const sessionId = handlerInput.requestEnvelope.session
                ? handlerInput.requestEnvelope.session.sessionId || ''
                : '';
            
            const response = await axios.post(`${HERMIONE_API_URL}/alexa/conversation`, {
                type: 'IntentRequest',
                message: userMessage || '',
                session_id: sessionId,
                user_id: '',
                locale: 'pt-BR'
            });
            
            return handlerInput.responseBuilder
                .speak(response.data.response_text)
                .reprompt(response.data.reprompt || 'Posso ajudar com mais alguma coisa?')
                .getResponse();
        } catch (error) {
            console.error('Error calling Hermione API:', error.message);
            if (error.response) {
                console.error('Response status:', error.response.status);
                console.error('Response data:', JSON.stringify(error.response.data));
            }
            return handlerInput.responseBuilder
                .speak('Desculpe, não consegui processar sua mensagem. Tente novamente.')
                .getResponse();
        }
    }
};

// Device Control Intent
const DeviceControlIntentHandler = {
    canHandle(handlerInput) {
        return Alexa.getRequestType(handlerInput.requestEnvelope) === 'IntentRequest'
            && Alexa.getIntentName(handlerInput.requestEnvelope) === 'DeviceControlIntent';
    },
    async handle(handlerInput) {
        const device = Alexa.getSlotValue(handlerInput.requestEnvelope, 'device');
        const action = Alexa.getSlotValue(handlerInput.requestEnvelope, 'action');
        
        try {
            const response = await axios.post(`${HERMIONE_API_URL}/devices/command`, {
                device_id: device,
                action: action
            });
            
            return handlerInput.responseBuilder
                .speak(`Ok, ${action} no dispositivo ${device}.`)
                .getResponse();
        } catch (error) {
            console.error('Error controlling device:', error.message);
            return handlerInput.responseBuilder
                .speak('Não consegui controlar o dispositivo. Verifique se está online.')
                .getResponse();
        }
    }
};

// Help Intent Handler
const HelpIntentHandler = {
    canHandle(handlerInput) {
        return Alexa.getRequestType(handlerInput.requestEnvelope) === 'IntentRequest'
            && Alexa.getIntentName(handlerInput.requestEnvelope) === 'AMAZON.HelpIntent';
    },
    handle(handlerInput) {
        const speakOutput = 'Você pode me pedir para controlar dispositivos, fazer perguntas ou conversar. O que gostaria?';
        return handlerInput.responseBuilder
            .speak(speakOutput)
            .reprompt(speakOutput)
            .getResponse();
    }
};

// Fallback Intent Handler - Routes unrecognized speech to Hermione
const FallbackIntentHandler = {
    canHandle(handlerInput) {
        return Alexa.getRequestType(handlerInput.requestEnvelope) === 'IntentRequest'
            && Alexa.getIntentName(handlerInput.requestEnvelope) === 'AMAZON.FallbackIntent';
    },
    async handle(handlerInput) {
        // Fallback captures free-form speech that doesn't match defined intents
        // Route it to Hermione as a general message
        const request = handlerInput.requestEnvelope.request;
        // Try to get the raw input from the request
        const userMessage = (request.intent && request.intent.slots && request.intent.slots.message)
            ? request.intent.slots.message.value || ''
            : '';

        if (!userMessage) {
            return handlerInput.responseBuilder
                .speak('Desculpe, não entendi. Pode repetir?')
                .reprompt('O que gostaria de saber?')
                .getResponse();
        }

        try {
            const sessionId = handlerInput.requestEnvelope.session
                ? handlerInput.requestEnvelope.session.sessionId || ''
                : '';

            const response = await axios.post(`${HERMIONE_API_URL}/alexa/conversation`, {
                type: 'IntentRequest',
                message: userMessage,
                session_id: sessionId,
                user_id: '',
                locale: 'pt-BR'
            });

            return handlerInput.responseBuilder
                .speak(response.data.response_text)
                .reprompt(response.data.reprompt || 'Posso ajudar com mais alguma coisa?')
                .getResponse();
        } catch (error) {
            console.error('Error calling Hermione API from fallback:', error.message);
            return handlerInput.responseBuilder
                .speak('Desculpe, não consegui processar. Tente novamente.')
                .reprompt('Posso ajudar com mais alguma coisa?')
                .getResponse();
        }
    }
};

// Session Ended Request Handler
const SessionEndedRequestHandler = {
    canHandle(handlerInput) {
        return Alexa.getRequestType(handlerInput.requestEnvelope) === 'SessionEndedRequest';
    },
    handle(handlerInput) {
        console.log(`Session ended: ${JSON.stringify(handlerInput.requestEnvelope.request)}`);
        return handlerInput.responseBuilder.getResponse();
    }
};

// Cancel and Stop Intent Handler
const CancelAndStopIntentHandler = {
    canHandle(handlerInput) {
        return Alexa.getRequestType(handlerInput.requestEnvelope) === 'IntentRequest'
            && (Alexa.getIntentName(handlerInput.requestEnvelope) === 'AMAZON.CancelIntent'
                || Alexa.getIntentName(handlerInput.requestEnvelope) === 'AMAZON.StopIntent');
    },
    handle(handlerInput) {
        return handlerInput.responseBuilder
            .speak('Até logo!')
            .getResponse();
    }
};

// Error Handler
const ErrorHandler = {
    canHandle() {
        return true;
    },
    handle(handlerInput, error) {
        console.error(`Error: ${error.message}`);
        return handlerInput.responseBuilder
            .speak('Desculpe, ocorreu um erro. Tente novamente.')
            .reprompt('O que gostaria de fazer?')
            .getResponse();
    }
};

// Lambda Handler
exports.handler = Alexa.SkillBuilders.custom()
    .addRequestHandlers(
        LaunchRequestHandler,
        HermioneMessageIntentHandler,
        DeviceControlIntentHandler,
        HelpIntentHandler,
        CancelAndStopIntentHandler,
        FallbackIntentHandler,
        SessionEndedRequestHandler,
    )
    .addErrorHandlers(ErrorHandler)
    .lambda();
