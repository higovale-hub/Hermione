import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter/material.dart';
import 'package:Hermione_app/screens/login_screen.dart';
import 'package:Hermione_app/models/device.dart';
import 'package:Hermione_app/models/message.dart';
import 'package:Hermione_app/models/auth_state.dart';

void main() {
  group('LoginScreen', () {
    testWidgets('renders email and password fields', (WidgetTester tester) async {
      await tester.pumpWidget(
        const ProviderScope(
          child: MaterialApp(home: LoginScreen()),
        ),
      );

      expect(find.text('Hermione'), findsOneWidget);
      expect(find.text('Sua assistente inteligente'), findsOneWidget);
      expect(find.byType(TextFormField), findsNWidgets(2));
      expect(find.text('Entrar'), findsOneWidget);
    });

    testWidgets('shows validation errors on empty submit', (WidgetTester tester) async {
      await tester.pumpWidget(
        const ProviderScope(
          child: MaterialApp(home: LoginScreen()),
        ),
      );

      // Submit button is disabled when fields are empty
      final button = tester.widget<FilledButton>(find.byType(FilledButton));
      expect(button.onPressed, isNull);

      // Interact with fields and clear them to trigger inline validation
      await tester.enterText(find.byType(TextFormField).first, 'a');
      await tester.enterText(find.byType(TextFormField).first, '');
      await tester.enterText(find.byType(TextFormField).last, 'a');
      await tester.enterText(find.byType(TextFormField).last, '');
      await tester.pump();

      expect(find.text('Email obrigatório'), findsOneWidget);
      expect(find.text('Mínimo 8 caracteres'), findsOneWidget);
    });

    testWidgets('validates email format', (WidgetTester tester) async {
      await tester.pumpWidget(
        const ProviderScope(
          child: MaterialApp(home: LoginScreen()),
        ),
      );

      // Enter invalid email
      await tester.enterText(find.byType(TextFormField).first, 'invalidemail');
      await tester.enterText(find.byType(TextFormField).last, 'password123');
      await tester.tap(find.text('Entrar'));
      await tester.pump();

      expect(find.text('Email inválido'), findsOneWidget);
    });
  });

  group('Message model', () {
    test('creates message from JSON', () {
      final msg = Message.fromJson({
        'id': '123',
        'content': 'Hello',
        'role': 'user',
        'timestamp': '2024-01-01T00:00:00Z',
      });
      expect(msg.id, '123');
      expect(msg.content, 'Hello');
      expect(msg.role, 'user');
      expect(msg.isUser, true);
      expect(msg.isAssistant, false);
    });

    test('creates assistant message from JSON', () {
      final msg = Message.fromJson({
        'id': '456',
        'content': 'Hi there',
        'role': 'assistant',
      });
      expect(msg.isAssistant, true);
      expect(msg.isUser, false);
    });

    test('toJson roundtrip', () {
      final msg = Message(
        id: '789',
        content: 'Test message',
        role: 'user',
      );
      final json = msg.toJson();
      expect(json['id'], '789');
      expect(json['content'], 'Test message');
      expect(json['role'], 'user');
    });
  });

  group('Device model', () {
    test('parses device from JSON', () {
      final device = Device.fromJson({
        'id': '1',
        'device_id': 'esp32_001',
        'name': 'Luz da Sala',
        'type': 'switch',
        'capabilities': ['turn_on', 'turn_off'],
        'status': 'online',
        'state': {'relay': 'on'},
        'last_seen': '2024-01-01T00:00:00Z',
      });

      expect(device.deviceId, 'esp32_001');
      expect(device.name, 'Luz da Sala');
      expect(device.type, 'switch');
      expect(device.isOnline, true);
      expect(device.capabilities, contains('turn_on'));
    });

    test('offline device detected correctly', () {
      final device = Device.fromJson({
        'id': '2',
        'device_id': 'esp32_002',
        'name': 'Sensor',
        'type': 'sensor',
        'status': 'offline',
      });

      expect(device.isOnline, false);
    });
  });

  group('AuthState model', () {
    test('initial state is not authenticated', () {
      const state = AuthState();
      expect(state.isAuthenticated, false);
      expect(state.isLoading, false);
      expect(state.token, null);
      expect(state.error, null);
    });

    test('copyWith preserves existing values', () {
      const state = AuthState(isAuthenticated: true, token: 'abc');
      final updated = state.copyWith(email: 'test@test.com');
      expect(updated.isAuthenticated, true);
      expect(updated.token, 'abc');
      expect(updated.email, 'test@test.com');
    });

    test('errorMessage alias works', () {
      const state = AuthState(error: 'some error');
      expect(state.errorMessage, 'some error');
    });
  });
}
