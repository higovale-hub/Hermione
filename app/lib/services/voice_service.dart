import 'dart:async';
import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:record/record.dart';
import 'package:audioplayers/audioplayers.dart';

import 'api_config.dart';

/// Service responsible for voice recording, transcription, synthesis, and playback.
///
/// Implements:
/// - startRecording: checks microphone permission, throws if denied
/// - stopRecording: validates minimum duration (>= 1s), returns null if too short
/// - Auto-stop at 120 seconds via internal timer
/// - transcribe: POST /voice/transcribe (multipart audio file)
/// - synthesize: POST /voice/synthesize (returns audio bytes)
class VoiceService {
  final AudioRecorder _recorder;
  final AudioPlayer _player;
  final Dio _dio;

  /// Maximum recording duration in seconds before auto-stop.
  static const int maxRecordingDurationSeconds = 120;

  /// Minimum recording duration in seconds required for transcription.
  static const int minRecordingDurationSeconds = 1;

  /// Tracks when recording started for duration calculation.
  DateTime? _recordingStartTime;

  /// Timer for auto-stopping recording at max duration.
  Timer? _autoStopTimer;

  /// Path of the current recording file.
  String? _currentRecordingPath;

  /// Path of the last completed recording (preserved after auto-stop for transcription).
  String? _lastRecordingPath;

  /// Callback invoked when auto-stop triggers (for provider integration).
  void Function()? onAutoStop;

  /// Returns the path of the last completed recording.
  /// Used by VoiceProvider to transcribe after auto-stop.
  String? get lastRecordingPath => _lastRecordingPath;

  VoiceService({
    AudioRecorder? recorder,
    AudioPlayer? player,
    Dio? dio,
    required String token,
  })  : _recorder = recorder ?? AudioRecorder(),
        _player = player ?? AudioPlayer(),
        _dio = dio ??
            Dio(BaseOptions(
              baseUrl: ApiConfig.baseUrl,
              headers: {
                'Authorization': 'Bearer $token',
              },
              connectTimeout: const Duration(seconds: 15),
              receiveTimeout: const Duration(seconds: 30),
            ));

  /// Whether the service is currently recording.
  bool get isRecording => _recordingStartTime != null;

  /// The elapsed recording duration, or Duration.zero if not recording.
  Duration get recordingDuration {
    if (_recordingStartTime == null) return Duration.zero;
    return DateTime.now().difference(_recordingStartTime!);
  }

  /// Start recording audio from the device microphone.
  ///
  /// Checks microphone permission first. If permission is denied,
  /// throws [VoicePermissionException].
  ///
  /// Records in m4a format (AAC codec) which is supported on both Android and iOS.
  /// Starts an auto-stop timer that will stop recording after [maxRecordingDurationSeconds].
  Future<void> startRecording() async {
    final hasPermission = await _recorder.hasPermission();
    if (!hasPermission) {
      throw VoicePermissionException(
        'Permissão de microfone negada. Habilite nas configurações do dispositivo.',
      );
    }

    if (kIsWeb) {
      _currentRecordingPath = '';
      await _recorder.start(
        const RecordConfig(
          encoder: AudioEncoder.opus,
          bitRate: 128000,
          sampleRate: 44100,
        ),
        path: '',
      );
    } else {
      // Generate a temporary file path for native recording.
      final tempDir = Directory.systemTemp;
      final timestamp = DateTime.now().millisecondsSinceEpoch;
      _currentRecordingPath = '${tempDir.path}/Hermione_recording_$timestamp.m4a';

      await _recorder.start(
        const RecordConfig(
          encoder: AudioEncoder.aacLc,
          bitRate: 128000,
          sampleRate: 44100,
        ),
        path: _currentRecordingPath!,
      );
    }

    _recordingStartTime = DateTime.now();

    // Start auto-stop timer at 120 seconds.
    _autoStopTimer?.cancel();
    _autoStopTimer = Timer(
      const Duration(seconds: maxRecordingDurationSeconds),
      () async {
        await _handleAutoStop();
      },
    );
  }

  /// Stop recording and return the path to the recorded audio file.
  ///
  /// Validates that the recording duration is at least [minDurationMs] (defaults
  /// to [minRecordingDurationSeconds] * 1000).
  Future<String?> stopRecording({int? minDurationMs}) async {
    // Cancel auto-stop timer since we're stopping manually.
    _autoStopTimer?.cancel();
    _autoStopTimer = null;

    if (_recordingStartTime == null) {
      return null;
    }

    if (!await _recorder.isRecording()) {
      _recordingStartTime = null;
      _currentRecordingPath = null;
      return null;
    }

    // Calculate duration before stopping.
    final duration = DateTime.now().difference(_recordingStartTime!);
    _recordingStartTime = null;

    final path = await _recorder.stop();

    final requiredMs = minDurationMs ?? (minRecordingDurationSeconds * 1000);
    // Check minimum duration requirement.
    if (duration.inMilliseconds < requiredMs) {
      // Discard recording file if too short (native platforms only).
      if (path != null && !kIsWeb) {
        try {
          final file = File(path);
          if (await file.exists()) {
            await file.delete();
          }
        } catch (_) {
          // Ignore cleanup errors.
        }
      }
      _currentRecordingPath = null;
      return null;
    }

    _currentRecordingPath = null;
    _lastRecordingPath = path;
    return path;
  }

  /// Handles the auto-stop when recording reaches maximum duration.
  Future<void> _handleAutoStop() async {
    if (_recordingStartTime == null) return;

    _autoStopTimer?.cancel();
    _autoStopTimer = null;

    if (await _recorder.isRecording()) {
      // Auto-stop: recording has reached max duration, so it's always >= 1s.
      _recordingStartTime = null;
      // Preserve the recording path for transcription after auto-stop.
      _lastRecordingPath = _currentRecordingPath;
      _currentRecordingPath = null;
      await _recorder.stop();

      // Notify the provider/consumer that auto-stop occurred.
      onAutoStop?.call();
    }
  }

  /// Send an audio file to the transcription endpoint.
  ///
  /// Posts the file as multipart/form-data to `/api/v1/voice/transcribe`.
  /// Returns the transcribed text string.
  ///
  /// Throws [VoiceException] if the request fails.
  Future<String> transcribe(String filePath) async {
    try {
      final MultipartFile multipartFile;
      if (kIsWeb) {
        final blobResp = await Dio().get<List<int>>(
          filePath,
          options: Options(responseType: ResponseType.bytes),
        );
        multipartFile = MultipartFile.fromBytes(
          blobResp.data ?? <int>[],
          filename: 'audio.webm',
        );
      } else {
        multipartFile = await MultipartFile.fromFile(
          filePath,
          filename: 'audio.m4a',
        );
      }

      final formData = FormData.fromMap({
        'file': multipartFile,
      });

      final response = await _dio.post(
        ApiConfig.transcribePath,
        data: formData,
        options: Options(
          headers: {'Content-Type': 'multipart/form-data'},
          sendTimeout: const Duration(seconds: 30),
          receiveTimeout: const Duration(seconds: 45),
        ),
      );

      final text = response.data is Map ? response.data['text'] : null;
      return (text ?? '').toString();
    } on DioException catch (e) {
      final body = e.response?.data;
      final detail = body is Map ? (body['detail'] ?? body['message']) : null;
      throw VoiceException(
        detail?.toString() ?? 'Erro ao transcrever áudio. Tente novamente.',
      );
    }
  }

  /// Synthesize speech audio from text.
  ///
  /// Posts to `/api/v1/voice/synthesize` and returns audio bytes (mp3).
  ///
  /// Throws [VoiceException] if the request fails.
  Future<Uint8List> synthesize(String text) async {
    try {
      final response = await _dio.post(
        ApiConfig.synthesizePath,
        data: {'text': text},
        options: Options(
          responseType: ResponseType.bytes,
          headers: {'Content-Type': 'application/json'},
        ),
      );

      return Uint8List.fromList(response.data as List<int>);
    } on DioException catch (e) {
      throw VoiceException(
        e.response?.data?['message'] ??
            'Erro ao sintetizar áudio. Tente novamente.',
      );
    }
  }

  /// Play audio bytes through the device speaker.
  Future<void> playAudio(Uint8List audioBytes) async {
    await _player.play(BytesSource(audioBytes));
  }

  /// Stop any currently playing audio.
  Future<void> stopPlayback() async {
    await _player.stop();
  }

  /// Release resources used by the recorder and player.
  Future<void> dispose() async {
    _autoStopTimer?.cancel();
    _autoStopTimer = null;
    _recordingStartTime = null;
    _currentRecordingPath = null;
    _lastRecordingPath = null;
    await _recorder.dispose();
    await _player.dispose();
  }
}

/// Exception thrown when microphone permission is denied.
class VoicePermissionException implements Exception {
  final String message;
  VoicePermissionException(this.message);

  @override
  String toString() => message;
}

/// Exception thrown when a voice operation fails.
class VoiceException implements Exception {
  final String message;
  VoiceException(this.message);

  @override
  String toString() => message;
}
