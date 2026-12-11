# Athena Mobile App (Flutter)

Flutter-based mobile application for the Athena intelligent conversational agent.

## Features

- **Authentication**: Email/password login with JWT token storage
- **Chat Interface**: Text messaging with real-time WebSocket support
- **Voice Interaction**: Record audio for transcription, play TTS responses
- **Device Control**: View and control IoT devices (ESP32)
- **Dark Theme**: Teal-accent dark mode UI

## Architecture

- **State Management**: Riverpod (StateNotifierProvider)
- **HTTP Client**: Dio with JWT interceptor
- **WebSocket**: web_socket_channel with auto-reconnect
- **Audio**: record (recording) + audioplayers (playback)
- **Secure Storage**: flutter_secure_storage for JWT tokens

## Project Structure

```
lib/
├── main.dart              # App entry point, MaterialApp + ProviderScope
├── models/
│   ├── auth_state.dart    # Authentication state model
│   ├── device.dart        # Device data model
│   └── message.dart       # Chat message model
├── providers/
│   ├── auth_provider.dart     # Login state + auto-login
│   ├── chat_provider.dart     # Message list + send/receive
│   ├── device_provider.dart   # Device list + commands
│   ├── voice_provider.dart    # Recording + transcription state
│   └── websocket_provider.dart # WebSocket connection lifecycle
├── screens/
│   ├── chat_screen.dart       # Chat UI with messages + voice
│   ├── devices_screen.dart    # Device list with actions
│   ├── home_screen.dart       # Bottom nav (Chat/Devices)
│   └── login_screen.dart      # Login form
└── services/
    ├── api_config.dart        # Base URL configuration
    ├── auth_service.dart      # POST /auth/login + token storage
    ├── chat_service.dart      # POST /conversation/message
    ├── device_service.dart    # GET /devices/ + POST /devices/command
    ├── voice_service.dart     # POST /voice/transcribe + /synthesize
    └── websocket_service.dart # WebSocket with reconnect logic
```

## Setup

1. Install Flutter SDK (>=3.16.0)
2. Run `flutter pub get` in this directory
3. Configure `lib/services/api_config.dart` with your backend URL
4. Run on device/emulator: `flutter run`

## API Configuration

Edit `lib/services/api_config.dart` to set the backend URL:
- Android emulator: `http://10.0.2.2:8000`
- iOS simulator: `http://localhost:8000`
- Physical device: Use your machine's local IP

## Permissions

- **Microphone**: Required for voice recording (Android + iOS)
- **Internet**: Required for API communication
- **Storage**: Required for temporary audio files (Android)
