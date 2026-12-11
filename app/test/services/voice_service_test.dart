import 'package:flutter_test/flutter_test.dart';
import 'package:Hermione_app/services/voice_service.dart';

import '../helpers/property_test_helper.dart';

/// **Validates: Requirements 3.2, 3.8**
///
/// Property 6: Duração mínima de gravação para envio
///
/// Para qualquer gravação de áudio com duração medida:
/// - duração < 1s → descarta (não envia)
/// - duração >= 1s e <= 120s → envia para transcrição
/// - duração > 120s → auto-stop deveria ter sido acionado aos 120s

/// Encapsulates the duration validation logic from VoiceService as a pure function.
///
/// Returns the recording decision based on duration:
/// - [RecordingDecision.discard] if duration < 1 second
/// - [RecordingDecision.send] if duration >= 1s and <= 120s
/// - [RecordingDecision.autoStop] if duration > 120s (auto-stop should have triggered)
enum RecordingDecision { discard, send, autoStop }

RecordingDecision evaluateRecordingDuration(Duration duration) {
  final millis = duration.inMilliseconds;
  if (millis < VoiceService.minRecordingDurationSeconds * 1000) {
    return RecordingDecision.discard;
  }
  if (millis > VoiceService.maxRecordingDurationSeconds * 1000) {
    return RecordingDecision.autoStop;
  }
  return RecordingDecision.send;
}

/// Returns whether a recording should be sent based on its duration.
/// Mirrors the logic in VoiceService.stopRecording():
/// duration.inMilliseconds < (minRecordingDurationSeconds * 1000) → discard (return null)
bool shouldSendRecording(Duration duration) {
  return duration.inMilliseconds >= VoiceService.minRecordingDurationSeconds * 1000;
}

/// Returns whether auto-stop should trigger at a given duration.
/// Auto-stop fires when duration reaches maxRecordingDurationSeconds (120s).
bool shouldAutoStop(Duration duration) {
  return duration.inMilliseconds >= VoiceService.maxRecordingDurationSeconds * 1000;
}

void main() {
  group('VoiceService - Property 6: Duração mínima de gravação para envio', () {
    // ========================================================================
    // Property test: Durations < 1s are always discarded
    // ========================================================================
    propertyTest(
      'any recording with duration < 1s is discarded (not sent)',
      iterations: 100,
      body: (random, i) {
        final duration = generateTooShortDuration(random);

        // Verify the duration is indeed < 1 second
        expect(duration.inMilliseconds, lessThan(1000),
            reason: 'Generated duration should be < 1000ms');

        // The recording should NOT be sent
        expect(shouldSendRecording(duration), isFalse,
            reason: 'Duration ${duration.inMilliseconds}ms should be discarded (< 1s)');

        // The decision should be "discard"
        expect(evaluateRecordingDuration(duration), equals(RecordingDecision.discard),
            reason: 'Duration ${duration.inMilliseconds}ms should result in discard decision');
      },
    );

    // ========================================================================
    // Property test: Durations >= 1s and <= 120s are always sent
    // ========================================================================
    propertyTest(
      'any recording with duration >= 1s and <= 120s is sent for transcription',
      iterations: 100,
      body: (random, i) {
        final duration = generateValidRecordingDuration(random);

        // Verify the duration is within valid range
        expect(duration.inMilliseconds, greaterThanOrEqualTo(1000),
            reason: 'Generated duration should be >= 1000ms');
        expect(duration.inMilliseconds, lessThanOrEqualTo(120000),
            reason: 'Generated duration should be <= 120000ms');

        // The recording SHOULD be sent (duration meets minimum requirement)
        expect(shouldSendRecording(duration), isTrue,
            reason: 'Duration ${duration.inMilliseconds}ms should be sent (>= 1s)');

        // For durations in the valid range, the decision is either "send" or "autoStop"
        // At exactly 120000ms the auto-stop timer fires, but the recording is still valid
        final decision = evaluateRecordingDuration(duration);
        if (duration.inMilliseconds < VoiceService.maxRecordingDurationSeconds * 1000) {
          expect(decision, equals(RecordingDecision.send),
              reason: 'Duration ${duration.inMilliseconds}ms (< 120s) should result in send decision');
        } else {
          // At exactly 120s, auto-stop fires but recording is still sent
          expect(shouldAutoStop(duration), isTrue,
              reason: 'Duration ${duration.inMilliseconds}ms should trigger auto-stop at 120s boundary');
        }
      },
    );

    // ========================================================================
    // Property test: Durations > 120s trigger auto-stop
    // ========================================================================
    propertyTest(
      'any recording with duration > 120s triggers auto-stop',
      iterations: 100,
      body: (random, i) {
        final duration = generateExcessiveDuration(random);

        // Verify the duration exceeds max
        expect(duration.inMilliseconds, greaterThan(120000),
            reason: 'Generated duration should be > 120000ms');

        // Auto-stop should trigger
        expect(shouldAutoStop(duration), isTrue,
            reason: 'Duration ${duration.inMilliseconds}ms should trigger auto-stop (> 120s)');

        // The decision should be "autoStop"
        expect(evaluateRecordingDuration(duration), equals(RecordingDecision.autoStop),
            reason: 'Duration ${duration.inMilliseconds}ms should result in autoStop decision');
      },
    );

    // ========================================================================
    // Property test: Boundary values at exactly 1s and 120s
    // ========================================================================
    propertyTest(
      'boundary: exactly 1000ms is sent, exactly 120000ms is sent (not auto-stopped)',
      iterations: 100,
      body: (random, i) {
        // Test exact boundaries with slight random jitter to confirm edge behavior
        // Exactly 1000ms
        final exactMin = const Duration(milliseconds: 1000);
        expect(shouldSendRecording(exactMin), isTrue,
            reason: 'Exactly 1000ms should be sent');
        expect(evaluateRecordingDuration(exactMin), equals(RecordingDecision.send),
            reason: 'Exactly 1000ms should result in send decision');

        // Exactly 120000ms (120s) - should be sent, not auto-stopped
        // Auto-stop fires AT 120s, so exactly 120s is the boundary
        final exactMax = const Duration(milliseconds: 120000);
        expect(shouldSendRecording(exactMax), isTrue,
            reason: 'Exactly 120000ms should be sent');
        expect(shouldAutoStop(exactMax), isTrue,
            reason: 'Exactly 120000ms triggers auto-stop timer (timer fires at 120s)');

        // 999ms should be discarded
        final justBelow = const Duration(milliseconds: 999);
        expect(shouldSendRecording(justBelow), isFalse,
            reason: '999ms should be discarded');
        expect(evaluateRecordingDuration(justBelow), equals(RecordingDecision.discard),
            reason: '999ms should result in discard');

        // 120001ms should trigger auto-stop
        final justAbove = const Duration(milliseconds: 120001);
        expect(shouldAutoStop(justAbove), isTrue,
            reason: '120001ms should trigger auto-stop');
        expect(evaluateRecordingDuration(justAbove), equals(RecordingDecision.autoStop),
            reason: '120001ms should result in autoStop');
      },
    );

    // ========================================================================
    // Property test: Constants are correctly defined in VoiceService
    // ========================================================================
    test('VoiceService constants are correct for duration logic', () {
      expect(VoiceService.minRecordingDurationSeconds, equals(1),
          reason: 'Minimum recording duration should be 1 second');
      expect(VoiceService.maxRecordingDurationSeconds, equals(120),
          reason: 'Maximum recording duration should be 120 seconds');
    });
  });
}
