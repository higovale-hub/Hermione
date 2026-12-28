import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:crypto/crypto.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:Hermione_app/providers/auth_provider.dart';
import 'package:Hermione_app/providers/chat_provider.dart';
import 'package:Hermione_app/services/audio_cache_manager.dart';
import 'package:Hermione_app/services/voice_service.dart';

/// Possible states of the voice interaction flow.
enum RecordingState {
  /// No voice activity.
  idle,

  /// Microphone is actively recording.
  recording,

  /// Audio is being transcribed or response is being generated.
  processing,

  /// Audio response is being played back.
  playing,
}

/// State for the voice provider.
///
/// Includes recording duration counter and playback progress for UI indicators.
/// Validates: Requirements 3.4, 3.5
class VoiceState {
  final RecordingState recordingState;
  final String? transcribedText;
  final String? error;
  final Duration recordingDuration;
  final double playbackProgress;

  /// When TTS fails, this holds the text that can be displayed as fallback.
  /// Validates: Requirements 3.10
  final String? fallbackText;

  const VoiceState({
    this.recordingState = RecordingState.idle,
    this.transcribedText,
    this.error,
    this.recordingDuration = Duration.zero,
    this.playbackProgress = 0.0,
    this.fallbackText,
  });

  VoiceState copyWith({
    RecordingState? recordingState,
    String? transcribedText,
    String? error,
    Duration? recordingDuration,
    double? playbackProgress,
    String? fallbackText,
  }) {
    return VoiceState(
      recordingState: recordingState ?? this.recordingState,
      transcribedText: transcribedText,
      error: error,
      recordingDuration: recordingDuration ?? this.recordingDuration,
      playbackProgress: playbackProgress ?? this.playbackProgress,
      fallbackText: fallbackText,
    );
  }

  bool get isRecording => recordingState == RecordingState.recording;
  bool get isProcessing => recordingState == RecordingState.processing;
  bool get isPlaying => recordingState == RecordingState.playing;
  bool get isIdle => recordingState == RecordingState.idle;

  /// Whether a text fallback is available (TTS failed but text is readable).
  bool get hasFallback => fallbackText != null && fallbackText!.isNotEmpty;
}

/// Provider for managing voice recording and playback state.
final voiceProvider = StateNotifierProvider<VoiceNotifier, VoiceState>((ref) {
  final authState = ref.watch(authProvider);
  return VoiceNotifier(ref: ref, token: authState.token);
});

/// Minimum hold duration before recording actually starts (500ms).
/// User must press and hold for at least this duration to activate recording.
/// Validates: Requirements 3.1
const Duration _minHoldDuration = Duration(milliseconds: 500);

/// Manages voice recording, transcription, synthesis, and playback.
///
/// Implements:
/// - Press-and-hold >= 500ms to activate recording (Req 3.1)
/// - Recording duration counter for UI (Req 3.4)
/// - Transcription integrated with ChatProvider (Req 3.7)
/// - TTS playback with progress (Req 3.5)
/// - Text fallback when TTS fails (Req 3.10)
/// - Permission check with error state (Req 3.6)
/// - Error recovery (Req 3.9)
class VoiceNotifier extends StateNotifier<VoiceState> {
  VoiceService? _voiceService;
  final Ref _ref;

  /// Audio cache for TTS responses to avoid redundant synthesis.
  /// Validates: Requirements 11.4
  final AudioCacheManager _audioCache = AudioCacheManager();

  /// Timer to check if the 500ms hold threshold is met.
  Timer? _holdTimer;

  /// Timer for updating the recording duration counter.
  Timer? _durationTimer;

  /// Timer for updating playback progress.
  Timer? _playbackProgressTimer;

  /// Whether recording has actually started (past the 500ms hold threshold).
  bool _recordingStarted = false;

  VoiceNotifier({required Ref ref, String? token})
      : _ref = ref,
        super(const VoiceState()) {
    if (token != null) {
      _voiceService = VoiceService(token: token);
      _voiceService!.onAutoStop = _handleAutoStop;
    }
  }

  /// Called when the user presses down on the mic button.
  ///
  /// Starts a 500ms timer. If the user holds for >= 500ms,
  /// recording begins. If released before 500ms, nothing happens.
  ///
  /// Validates: Requirements 3.1
  Future<void> startRecording() async {
    if (_voiceService == null) {
      state = state.copyWith(
        error: 'Faça login para usar o comando de voz.',
      );
      return;
    }
    if (!state.isIdle) return;

    _recordingStarted = false;

    // Start the 500ms hold timer
    _holdTimer?.cancel();
    _holdTimer = Timer(_minHoldDuration, () async {
      await _activateRecording();
    });
  }

  /// Starts recording immediately without waiting for a hold timer.
  /// Ideal for tap-to-toggle and web browser user-gesture requirements.
  Future<void> startRecordingImmediately() async {
    if (_voiceService == null) {
      final token = _ref.read(authProvider).token;
      if (token != null && token.isNotEmpty) {
        _voiceService = VoiceService(token: token);
        _voiceService!.onAutoStop = _handleAutoStop;
      } else {
        state = state.copyWith(
          error: 'Faça login para usar o comando de voz.',
        );
        return;
      }
    }
    if (!state.isIdle) return;

    _holdTimer?.cancel();
    _holdTimer = null;
    _recordingStarted = false;
    await _activateRecording();
  }

  /// Cancels an active recording without sending for transcription.
  Future<void> cancelRecording() async {
    _holdTimer?.cancel();
    _holdTimer = null;
    _stopDurationCounter();
    _recordingStarted = false;
    try {
      await _voiceService?.stopRecording();
    } catch (_) {}
    state = state.copyWith(
      recordingState: RecordingState.idle,
      recordingDuration: Duration.zero,
      error: null,
    );
  }

  /// Clears any current voice error message.
  void clearError() {
    state = state.copyWith(error: null);
  }

  /// Actually starts the recording after the 500ms hold threshold.
  Future<void> _activateRecording() async {
    if (_voiceService == null) return;

    try {
      await _voiceService!.startRecording();
      _recordingStarted = true;

      state = state.copyWith(
        recordingState: RecordingState.recording,
        recordingDuration: Duration.zero,
        error: null,
        fallbackText: null,
      );

      // Start duration counter that updates every 100ms
      _startDurationCounter();
    } on VoicePermissionException catch (e) {
      _recordingStarted = false;
      state = state.copyWith(
        error: e.message,
      );
    } catch (e) {
      _recordingStarted = false;
      state = state.copyWith(
        error: e.toString(),
      );
    }
  }

  /// Starts a periodic timer to update the recording duration counter.
  /// Updates state every 100ms for smooth UI counter display.
  ///
  /// Validates: Requirements 3.4
  void _startDurationCounter() {
    _durationTimer?.cancel();
    _durationTimer = Timer.periodic(const Duration(milliseconds: 100), (_) {
      if (_voiceService != null && _recordingStarted) {
        state = state.copyWith(
          recordingDuration: _voiceService!.recordingDuration,
        );
      }
    });
  }

  /// Stops the duration counter timer.
  void _stopDurationCounter() {
    _durationTimer?.cancel();
    _durationTimer = null;
  }

  /// Stop recording and send audio for transcription.
  ///
  /// If the user releases before 500ms hold, cancels without recording.
  /// After successful transcription, adds the text as a user message
  /// to the ChatProvider for normal conversation flow.
  ///
  /// Returns transcribed text or null on failure.
  ///
  /// Validates: Requirements 3.1, 3.7, 3.9
  Future<String?> stopRecordingAndTranscribe() async {
    if (_voiceService == null) return null;

    // Cancel the hold timer if it hasn't fired yet
    _holdTimer?.cancel();
    _holdTimer = null;

    // If recording never started (released before 500ms), do nothing
    if (!_recordingStarted) {
      return null;
    }

    _stopDurationCounter();
    _recordingStarted = false;

    state = state.copyWith(
      recordingState: RecordingState.processing,
      recordingDuration: Duration.zero,
    );

    try {
      final filePath = await _voiceService!.stopRecording(minDurationMs: 400);
      if (filePath == null) {
        // Recording was too short (< 400ms): notify user instead of silent fail
        state = state.copyWith(
          recordingState: RecordingState.idle,
          error: 'Áudio muito curto. Fale um pouco mais antes de parar.',
        );
        return null;
      }

      final text = await _voiceService!.transcribe(filePath);
      if (text.trim().isEmpty) {
        state = state.copyWith(
          recordingState: RecordingState.idle,
          error: 'Não foi possível identificar fala no áudio.',
        );
        return null;
      }
      state = state.copyWith(
        recordingState: RecordingState.idle,
        transcribedText: text,
      );

      // Integrate with ChatProvider: add transcribed text as user message
      // Validates: Requirements 3.7
      _sendTranscriptionToChat(text);

      return text;
    } catch (e) {
      state = state.copyWith(
        recordingState: RecordingState.idle,
        error: e.toString(),
      );
      return null;
    }
  }

  /// Sends transcribed text to the ChatProvider as a user message.
  ///
  /// This integrates the voice flow with the chat flow:
  /// transcription → user message → backend processes → response.
  ///
  /// Validates: Requirements 3.7
  void _sendTranscriptionToChat(String text) {
    try {
      _ref.read(chatProvider.notifier).sendMessage(text);
    } catch (_) {
      // If chat sending fails, the text is still in transcribedText
      // so the UI can display it and the user can retry.
    }
  }

  /// Synthesize and play audio for a text response.
  ///
  /// Called after the agent responds to a voice-initiated message.
  /// Sets state to [RecordingState.playing] during playback.
  /// Tracks playback progress (0.0-1.0) for the progress bar.
  ///
  /// Uses [AudioCacheManager] to cache TTS audio and avoid redundant
  /// synthesis calls for repeated responses.
  ///
  /// If synthesis or playback fails, sets the fallbackText so the UI
  /// can display the text response instead of audio.
  ///
  /// Validates: Requirements 3.3, 3.5, 3.10, 11.4
  Future<void> synthesizeAndPlay(String text) async {
    if (_voiceService == null) return;

    state = state.copyWith(
      recordingState: RecordingState.playing,
      playbackProgress: 0.0,
      fallbackText: null,
    );

    try {
      // Generate cache key from text content hash
      final cacheKey = _generateCacheKey(text);

      // Check cache first — avoids redundant TTS synthesis
      Uint8List? audioBytes = _audioCache.get(cacheKey);

      if (audioBytes == null) {
        // Cache miss: synthesize and store
        audioBytes = await _voiceService!.synthesize(text);
        _audioCache.put(cacheKey, audioBytes);
      }

      // Start playback progress simulation
      _startPlaybackProgress(audioBytes.length);

      await _voiceService!.playAudio(audioBytes);

      _stopPlaybackProgress();
      state = state.copyWith(
        recordingState: RecordingState.idle,
        playbackProgress: 1.0,
      );
    } catch (e) {
      _stopPlaybackProgress();
      // TTS failed: provide text as fallback
      // Validates: Requirements 3.10
      state = state.copyWith(
        recordingState: RecordingState.idle,
        playbackProgress: 0.0,
        error: 'Erro ao reproduzir áudio. Resposta disponível em texto.',
        fallbackText: text,
      );
    }
  }

  /// Generates a cache key for TTS audio based on text content.
  ///
  /// Uses SHA-256 hash of the trimmed, lowercased text to produce
  /// a consistent key regardless of minor formatting differences.
  String _generateCacheKey(String text) {
    final normalized = text.trim().toLowerCase();
    final bytes = utf8.encode(normalized);
    final digest = sha256.convert(bytes);
    return 'tts_${digest.toString()}';
  }

  /// Exposes the audio cache for resource management.
  ///
  /// Allows external callers (e.g., memory pressure handlers)
  /// to release non-visible conversation audio.
  AudioCacheManager get audioCache => _audioCache;

  /// Starts a timer that simulates playback progress updates.
  ///
  /// Estimates playback duration based on audio size (mp3 at ~128kbps).
  /// Updates playbackProgress from 0.0 to ~1.0 over the estimated duration.
  ///
  /// Validates: Requirements 3.5
  void _startPlaybackProgress(int audioSizeBytes) {
    _stopPlaybackProgress();

    // Estimate duration: 128kbps = 16000 bytes/second
    const bytesPerSecond = 16000;
    final estimatedDurationMs =
        ((audioSizeBytes / bytesPerSecond) * 1000).round();
    final totalMs = estimatedDurationMs > 0 ? estimatedDurationMs : 3000;

    const updateIntervalMs = 100;
    var elapsedMs = 0;

    _playbackProgressTimer =
        Timer.periodic(const Duration(milliseconds: updateIntervalMs), (_) {
      elapsedMs += updateIntervalMs;
      final progress = (elapsedMs / totalMs).clamp(0.0, 0.95);
      if (mounted) {
        state = state.copyWith(playbackProgress: progress);
      }
      if (elapsedMs >= totalMs) {
        _stopPlaybackProgress();
      }
    });
  }

  /// Stops the playback progress timer.
  void _stopPlaybackProgress() {
    _playbackProgressTimer?.cancel();
    _playbackProgressTimer = null;
  }

  /// Stop any currently playing audio.
  ///
  /// Validates: Requirements 3.5
  Future<void> stopPlayback() async {
    if (_voiceService == null) return;

    _stopPlaybackProgress();

    try {
      await _voiceService!.stopPlayback();
    } catch (_) {}
    state = state.copyWith(
      recordingState: RecordingState.idle,
      playbackProgress: 0.0,
    );
  }

  /// Handles auto-stop callback from VoiceService when recording
  /// reaches 120 seconds maximum duration.
  ///
  /// Automatically triggers transcription after auto-stop.
  void _handleAutoStop() {
    _stopDurationCounter();
    _recordingStarted = false;

    state = state.copyWith(
      recordingState: RecordingState.processing,
      recordingDuration: const Duration(seconds: 120),
    );

    // Auto-stop already stopped recording in VoiceService,
    // so we just need to transcribe
    _transcribeAfterAutoStop();
  }

  /// Transcribes the audio file after auto-stop.
  Future<void> _transcribeAfterAutoStop() async {
    if (_voiceService == null) return;

    try {
      // The file path from auto-stop is stored internally by VoiceService
      // We need to use the last recording path
      final filePath = _voiceService!.lastRecordingPath;
      if (filePath == null) {
        state = state.copyWith(recordingState: RecordingState.idle);
        return;
      }

      final text = await _voiceService!.transcribe(filePath);
      state = state.copyWith(
        recordingState: RecordingState.idle,
        transcribedText: text,
      );

      // Send to chat
      _sendTranscriptionToChat(text);
    } catch (e) {
      state = state.copyWith(
        recordingState: RecordingState.idle,
        error: e.toString(),
      );
    }
  }

  /// Toggle recording on/off immediately (tap-to-toggle mode).
  ///
  /// If idle, starts recording right away (preserving web user gesture).
  /// If recording, stops and transcribes.
  /// Returns the transcribed text when stopping, null otherwise.
  Future<String?> toggleRecording() async {
    if (state.isRecording) {
      return await stopRecordingAndTranscribe();
    } else if (state.isIdle) {
      await startRecordingImmediately();
      return null;
    }
    return null;
  }

  /// Reset the voice state to idle.
  void reset() {
    _holdTimer?.cancel();
    _holdTimer = null;
    _stopDurationCounter();
    _stopPlaybackProgress();
    _recordingStarted = false;
    state = const VoiceState();
  }

  @override
  void dispose() {
    _holdTimer?.cancel();
    _stopDurationCounter();
    _stopPlaybackProgress();
    _voiceService?.dispose();
    super.dispose();
  }
}
