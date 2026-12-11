import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../helpers/personality_mode_helper.dart';
import '../models/chat_message.dart';
import '../providers/auth_provider.dart';
import '../providers/chat_provider.dart';
import '../providers/voice_provider.dart';
import '../services/websocket_service.dart' show WebSocketConnectionState;

/// Chat screen with message list, text input, voice controls,
/// personality mode indicator, and connection state indicators.
///
/// Validates: Requirements 2.1, 2.2, 2.4, 2.5, 2.8, 3.1, 3.4, 3.5,
///            4.1, 4.2, 4.3, 4.4, 4.5, 9.2, 11.1, 11.6
class ChatScreen extends ConsumerStatefulWidget {
  const ChatScreen({super.key});

  @override
  ConsumerState<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends ConsumerState<ChatScreen> {
  final _textController = TextEditingController();
  final _scrollController = ScrollController();

  /// Flag to track if the current message flow was initiated by voice.
  /// When true, the assistant response will be synthesized and played as audio.
  bool _voiceInitiated = false;

  /// Tracks the character count for the input field.
  int _charCount = 0;

  /// Timestamp when long press started on mic button.
  DateTime? _micPressStart;

  /// Timer for the 500ms hold threshold.
  Timer? _holdTimer;

  @override
  void initState() {
    super.initState();
    _textController.addListener(_onTextChanged);
  }

  @override
  void dispose() {
    _textController.removeListener(_onTextChanged);
    _textController.dispose();
    _scrollController.dispose();
    _holdTimer?.cancel();
    super.dispose();
  }

  void _onTextChanged() {
    setState(() {
      _charCount = _textController.text.length;
    });
  }

  /// Whether the current text input is valid for sending.
  bool get _isMessageValid {
    final text = _textController.text.trim();
    return text.isNotEmpty && text.length <= 2000;
  }

  void _sendMessage() {
    final text = _textController.text.trim();
    if (!_isMessageValid) return;

    ref.read(chatProvider.notifier).sendMessage(text);
    _textController.clear();
    _scrollToBottom();
  }

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scrollController.hasClients) {
        _scrollController.animateTo(
          _scrollController.position.maxScrollExtent,
          duration: const Duration(milliseconds: 300),
          curve: Curves.easeOut,
        );
      }
    });
  }

  /// Handles long press start on mic button (>= 500ms to activate).
  /// Validates: Requirements 3.1
  void _onMicLongPressStart(LongPressStartDetails details) {
    _micPressStart = DateTime.now();
    _holdTimer?.cancel();
    _holdTimer = Timer(const Duration(milliseconds: 500), () async {
      await ref.read(voiceProvider.notifier).startRecording();
    });
  }

  /// Handles long press end on mic button.
  /// Validates: Requirements 3.1
  void _onMicLongPressEnd(LongPressEndDetails details) {
    _holdTimer?.cancel();
    _holdTimer = null;

    final voiceState = ref.read(voiceProvider);
    if (voiceState.isRecording) {
      _stopRecordingAndProcess();
    }
    _micPressStart = null;
  }

  Future<void> _stopRecordingAndProcess() async {
    final text =
        await ref.read(voiceProvider.notifier).stopRecordingAndTranscribe();
    if (text != null && text.isNotEmpty) {
      _voiceInitiated = true;
      _scrollToBottom();
    }
  }

  /// Attempts manual WebSocket reconnection.
  /// Validates: Requirements 2.8
  void _reconnectWebSocket() {
    final wsService = ref.read(webSocketServiceProvider);
    final authState = ref.read(authProvider);
    final token = authState.token;
    if (token != null) {
      wsService.connect(token);
    }
  }

  @override
  Widget build(BuildContext context) {
    final chatState = ref.watch(chatProvider);
    final voiceState = ref.watch(voiceProvider);
    final wsConnectionState = ref.watch(webSocketConnectionStateProvider);

    // Scroll to bottom when new messages arrive and auto-play voice response
    ref.listen<ChatState>(chatProvider, (previous, next) {
      if (previous != null && next.messages.length > previous.messages.length) {
        _scrollToBottom();

        // If the message was voice-initiated and a new assistant message arrived,
        // synthesize and play the response as audio.
        if (_voiceInitiated &&
            !next.isLoading &&
            next.messages.last.role == 'assistant') {
          _voiceInitiated = false;
          ref
              .read(voiceProvider.notifier)
              .synthesizeAndPlay(next.messages.last.content);
        }
      }
    });

    // Show voice errors as snackbar
    ref.listen<VoiceState>(voiceProvider, (previous, next) {
      if (next.error != null &&
          next.error!.isNotEmpty &&
          (previous == null || previous.error != next.error)) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(next.error!),
            backgroundColor: Colors.red.shade700,
            behavior: SnackBarBehavior.floating,
          ),
        );
      }
    });

    // Get personality mode display
    final modeDisplay =
        getPersonalityModeDisplay(chatState.personalityMode) ??
            getPersonalityModeDisplay('nerd')!;

    // Determine if WebSocket is in error state for reconnection button
    final isWsError = wsConnectionState.when(
      data: (state) => state == WebSocketConnectionState.error,
      loading: () => false,
      error: (_, __) => false,
    );

    // Connection slow indicator: retryQueue has pending messages
    final hasSlowConnection =
        chatState.retryQueue != null && chatState.retryQueue!.hasPending;

    return Scaffold(
      appBar: AppBar(
        title: AnimatedSwitcher(
          duration: const Duration(milliseconds: 300),
          child: Row(
            key: ValueKey(chatState.personalityMode),
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                modeDisplay.emoji,
                style: const TextStyle(fontSize: 20),
              ),
              const SizedBox(width: 8),
              Text(
                modeDisplay.text,
                style: const TextStyle(fontSize: 16),
              ),
            ],
          ),
        ),
        centerTitle: true,
        actions: [
          if (isWsError)
            IconButton(
              onPressed: _reconnectWebSocket,
              icon: const Icon(Icons.refresh),
              tooltip: 'Reconectar',
              color: Colors.orange,
            ),
        ],
      ),
      body: Column(
        children: [
          // Connection slow indicator (latency > 5s, pending messages)
          // Validates: Requirements 11.6
          if (hasSlowConnection)
            Container(
              width: double.infinity,
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              color: Colors.orange.shade900.withOpacity(0.3),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Icon(Icons.signal_wifi_statusbar_connected_no_internet_4,
                      color: Colors.orange.shade300, size: 16),
                  const SizedBox(width: 8),
                  Text(
                    'Conexão lenta — mensagens na fila',
                    style: TextStyle(
                      color: Colors.orange.shade300,
                      fontSize: 12,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                ],
              ),
            ),

          // WebSocket error banner with reconnect button
          // Validates: Requirements 2.8
          if (isWsError)
            Container(
              width: double.infinity,
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
              color: Colors.red.shade900.withOpacity(0.3),
              child: Row(
                children: [
                  Icon(Icons.wifi_off, color: Colors.red.shade300, size: 18),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      'Conexão perdida',
                      style: TextStyle(
                          color: Colors.red.shade300, fontSize: 13),
                    ),
                  ),
                  TextButton.icon(
                    onPressed: _reconnectWebSocket,
                    icon: Icon(Icons.refresh,
                        size: 16, color: Colors.red.shade300),
                    label: Text('Reconectar',
                        style: TextStyle(color: Colors.red.shade300)),
                  ),
                ],
              ),
            ),

          // Error banner
          if (chatState.error != null)
            _ErrorBanner(
              message: chatState.error!,
              onDismiss: () => ref.read(chatProvider.notifier).dismissError(),
            ),

          // Recording indicator with wave animation and duration counter
          // Validates: Requirements 3.4
          if (voiceState.isRecording)
            _RecordingIndicator(duration: voiceState.recordingDuration),

          // Playback progress bar
          // Validates: Requirements 3.5
          if (voiceState.isPlaying)
            _PlaybackIndicator(
              progress: voiceState.playbackProgress,
              onStop: () => ref.read(voiceProvider.notifier).stopPlayback(),
            ),

          // Message list
          Expanded(
            child: chatState.messages.isEmpty
                ? _buildEmptyState()
                : ListView.builder(
                    controller: _scrollController,
                    padding: const EdgeInsets.symmetric(
                      horizontal: 16,
                      vertical: 12,
                    ),
                    itemCount: chatState.messages.length,
                    itemBuilder: (context, index) {
                      return _MessageBubble(
                          message: chatState.messages[index]);
                    },
                  ),
          ),

          // Typing indicator while waiting for assistant response
          // Validates: Requirements 2.4
          if (chatState.isLoading)
            const Padding(
              padding: EdgeInsets.symmetric(horizontal: 16, vertical: 4),
              child: _TypingIndicator(),
            ),

          // Input area with text field, mic button, and send button
          _buildInputArea(context, chatState.isLoading, voiceState),
        ],
      ),
    );
  }

  /// Empty state shown when no messages have been sent yet.
  Widget _buildEmptyState() {
    return Center(
      child: Column(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Icon(
            Icons.chat_bubble_outline,
            size: 64,
            color: Colors.grey.shade600,
          ),
          const SizedBox(height: 16),
          Text(
            'Olá! Eu sou a Hermione.',
            style: TextStyle(
              fontSize: 18,
              fontWeight: FontWeight.w500,
              color: Colors.grey.shade400,
            ),
          ),
          const SizedBox(height: 8),
          Text(
            'Como posso te ajudar?',
            style: TextStyle(fontSize: 14, color: Colors.grey.shade500),
          ),
        ],
      ),
    );
  }

  /// Bottom input area with microphone, text field, char counter, and send.
  /// Validates: Requirements 2.1, 2.2, 3.1
  Widget _buildInputArea(
      BuildContext context, bool isLoading, VoiceState voiceState) {
    final isRecording = voiceState.isRecording;
    final isOverLimit = _charCount > 2000;

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 8),
      decoration: BoxDecoration(
        color: Theme.of(context).colorScheme.surface,
        boxShadow: [
          BoxShadow(
            color: Colors.black.withOpacity(0.1),
            blurRadius: 4,
            offset: const Offset(0, -2),
          ),
        ],
      ),
      child: SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                // Microphone button — press-and-hold >= 500ms to activate
                // Validates: Requirements 3.1
                GestureDetector(
                  onLongPressStart: (isLoading || voiceState.isProcessing ||
                          voiceState.isPlaying)
                      ? null
                      : _onMicLongPressStart,
                  onLongPressEnd: (isLoading || voiceState.isProcessing ||
                          voiceState.isPlaying)
                      ? null
                      : _onMicLongPressEnd,
                  child: AnimatedContainer(
                    duration: const Duration(milliseconds: 200),
                    width: 44,
                    height: 44,
                    decoration: BoxDecoration(
                      color: isRecording
                          ? Colors.red
                          : Theme.of(context).colorScheme.primary,
                      shape: BoxShape.circle,
                      boxShadow: isRecording
                          ? [
                              BoxShadow(
                                color: Colors.red.withOpacity(0.4),
                                blurRadius: 8,
                                spreadRadius: 2,
                              ),
                            ]
                          : null,
                    ),
                    child: Icon(
                      isRecording ? Icons.stop : Icons.mic,
                      color: Colors.white,
                      size: 22,
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                // Text input with 2000 char limit
                Expanded(
                  child: TextField(
                    controller: _textController,
                    enabled: !isLoading && !isRecording,
                    maxLines: 4,
                    minLines: 1,
                    maxLength: 2000,
                    textCapitalization: TextCapitalization.sentences,
                    decoration: InputDecoration(
                      hintText: isRecording
                          ? 'Gravando áudio...'
                          : 'Digite uma mensagem...',
                      border: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(24),
                        borderSide: BorderSide.none,
                      ),
                      filled: true,
                      fillColor: Theme.of(context)
                          .colorScheme
                          .surfaceContainerHighest
                          .withOpacity(0.5),
                      contentPadding: const EdgeInsets.symmetric(
                        horizontal: 16,
                        vertical: 10,
                      ),
                      counterText: '$_charCount/2000',
                      counterStyle: TextStyle(
                        color: isOverLimit
                            ? Colors.red
                            : Colors.grey.shade500,
                        fontSize: 11,
                      ),
                    ),
                    textInputAction: TextInputAction.send,
                    onSubmitted: (_) => _sendMessage(),
                  ),
                ),
                const SizedBox(width: 4),
                // Send button — disabled when message invalid
                // Validates: Requirements 2.2
                IconButton.filled(
                  onPressed:
                      (isLoading || isRecording || !_isMessageValid)
                          ? null
                          : _sendMessage,
                  icon: const Icon(Icons.send),
                  tooltip: 'Enviar',
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

/// Error banner displayed at the top of the chat.
class _ErrorBanner extends StatelessWidget {
  const _ErrorBanner({required this.message, required this.onDismiss});

  final String message;
  final VoidCallback onDismiss;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
      color: Colors.red.shade900.withOpacity(0.3),
      child: Row(
        children: [
          Icon(Icons.error_outline, color: Colors.red.shade300, size: 20),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              message,
              style: TextStyle(color: Colors.red.shade300, fontSize: 13),
            ),
          ),
          GestureDetector(
            onTap: onDismiss,
            child: Icon(Icons.close, color: Colors.red.shade300, size: 18),
          ),
        ],
      ),
    );
  }
}

/// Recording indicator with wave animation and duration counter.
/// Validates: Requirements 3.4
class _RecordingIndicator extends StatefulWidget {
  const _RecordingIndicator({required this.duration});
  final Duration duration;

  @override
  State<_RecordingIndicator> createState() => _RecordingIndicatorState();
}

class _RecordingIndicatorState extends State<_RecordingIndicator>
    with SingleTickerProviderStateMixin {
  late AnimationController _waveController;

  @override
  void initState() {
    super.initState();
    _waveController = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 1000),
    )..repeat();
  }

  @override
  void dispose() {
    _waveController.dispose();
    super.dispose();
  }

  String _formatDuration(Duration d) {
    final minutes = d.inMinutes.remainder(60).toString().padLeft(2, '0');
    final seconds = d.inSeconds.remainder(60).toString().padLeft(2, '0');
    return '$minutes:$seconds';
  }

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(vertical: 10, horizontal: 16),
      color: Colors.red.shade900.withOpacity(0.2),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          // Pulsing record dot
          _PulsingDot(color: Colors.red),
          const SizedBox(width: 10),
          // Wave animation bars
          AnimatedBuilder(
            animation: _waveController,
            builder: (context, _) {
              return Row(
                mainAxisSize: MainAxisSize.min,
                children: List.generate(5, (index) {
                  final offset = index * 0.15;
                  final value =
                      ((_waveController.value + offset) % 1.0);
                  final height = 8.0 + (12.0 * _waveHeight(value));
                  return Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 2),
                    child: AnimatedContainer(
                      duration: const Duration(milliseconds: 100),
                      width: 3,
                      height: height,
                      decoration: BoxDecoration(
                        color: Colors.red.shade300,
                        borderRadius: BorderRadius.circular(2),
                      ),
                    ),
                  );
                }),
              );
            },
          ),
          const SizedBox(width: 12),
          // Duration counter
          Text(
            _formatDuration(widget.duration),
            style: TextStyle(
              color: Colors.red.shade300,
              fontWeight: FontWeight.w600,
              fontSize: 14,
              fontFeatures: const [FontFeature.tabularFigures()],
            ),
          ),
        ],
      ),
    );
  }

  double _waveHeight(double value) {
    // Sine-like wave for smooth animation
    return (0.5 + 0.5 * (1.0 - (2.0 * value - 1.0).abs()));
  }
}

/// Playback progress indicator with stop button.
/// Validates: Requirements 3.5
class _PlaybackIndicator extends StatelessWidget {
  const _PlaybackIndicator({
    required this.progress,
    required this.onStop,
  });

  final double progress;
  final VoidCallback onStop;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(vertical: 8, horizontal: 16),
      color: Colors.teal.shade900.withOpacity(0.2),
      child: Row(
        children: [
          Icon(Icons.volume_up, color: Colors.tealAccent, size: 18),
          const SizedBox(width: 10),
          Expanded(
            child: ClipRRect(
              borderRadius: BorderRadius.circular(4),
              child: LinearProgressIndicator(
                value: progress,
                backgroundColor: Colors.grey.shade800,
                valueColor:
                    const AlwaysStoppedAnimation<Color>(Colors.tealAccent),
                minHeight: 4,
              ),
            ),
          ),
          const SizedBox(width: 10),
          GestureDetector(
            onTap: onStop,
            child: Icon(Icons.stop_circle_outlined,
                color: Colors.tealAccent, size: 24),
          ),
        ],
      ),
    );
  }
}

/// Chat bubble displaying a single message with role-based styling.
/// User messages: right-aligned with tealAccent background.
/// Assistant messages: left-aligned with grey background.
/// Validates: Requirements 9.2
class _MessageBubble extends StatelessWidget {
  const _MessageBubble({required this.message});

  final ChatMessage message;

  @override
  Widget build(BuildContext context) {
    final isUser = message.role == 'user';

    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        mainAxisAlignment:
            isUser ? MainAxisAlignment.end : MainAxisAlignment.start,
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          // Assistant avatar
          if (!isUser)
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: CircleAvatar(
                radius: 14,
                backgroundColor: Colors.grey.shade800,
                child: const Icon(
                  Icons.assistant,
                  size: 16,
                  color: Colors.tealAccent,
                ),
              ),
            ),
          // Message bubble
          Flexible(
            child: Container(
              constraints: BoxConstraints(
                maxWidth: MediaQuery.of(context).size.width * 0.75,
              ),
              padding:
                  const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
              decoration: BoxDecoration(
                color: isUser
                    ? Colors.tealAccent.withOpacity(0.15)
                    : Colors.grey.shade800,
                borderRadius: BorderRadius.only(
                  topLeft: const Radius.circular(16),
                  topRight: const Radius.circular(16),
                  bottomLeft: Radius.circular(isUser ? 16 : 4),
                  bottomRight: Radius.circular(isUser ? 4 : 16),
                ),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    message.content,
                    style: TextStyle(
                      color: isUser ? Colors.tealAccent : Colors.white70,
                      fontSize: 15,
                    ),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    _formatTimestamp(message.timestamp),
                    style: TextStyle(
                      color: isUser
                          ? Colors.tealAccent.withOpacity(0.6)
                          : Colors.white38,
                      fontSize: 11,
                    ),
                  ),
                ],
              ),
            ),
          ),
          if (isUser) const SizedBox(width: 8),
        ],
      ),
    );
  }

  String _formatTimestamp(DateTime? timestamp) {
    if (timestamp == null) return '';
    final hour = timestamp.hour.toString().padLeft(2, '0');
    final minute = timestamp.minute.toString().padLeft(2, '0');
    return '$hour:$minute';
  }
}

/// Animated typing indicator shown while waiting for assistant response.
/// Displays "Hermione está pensando..." with animated dots.
/// Validates: Requirements 2.4
class _TypingIndicator extends StatefulWidget {
  const _TypingIndicator();

  @override
  State<_TypingIndicator> createState() => _TypingIndicatorState();
}

class _TypingIndicatorState extends State<_TypingIndicator>
    with SingleTickerProviderStateMixin {
  late AnimationController _controller;

  @override
  void initState() {
    super.initState();
    _controller = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 1200),
    )..repeat();
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        CircleAvatar(
          radius: 14,
          backgroundColor: Colors.grey.shade800,
          child: const Icon(
            Icons.assistant,
            size: 16,
            color: Colors.tealAccent,
          ),
        ),
        const SizedBox(width: 8),
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
          decoration: BoxDecoration(
            color: Colors.grey.shade800,
            borderRadius: const BorderRadius.only(
              topLeft: Radius.circular(16),
              topRight: Radius.circular(16),
              bottomLeft: Radius.circular(4),
              bottomRight: Radius.circular(16),
            ),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                'Hermione está pensando',
                style: TextStyle(
                  color: Colors.white54,
                  fontSize: 13,
                  fontStyle: FontStyle.italic,
                ),
              ),
              const SizedBox(width: 4),
              AnimatedBuilder(
                animation: _controller,
                builder: (context, _) {
                  return Row(
                    mainAxisSize: MainAxisSize.min,
                    children: List.generate(3, (index) {
                      final delay = index * 0.3;
                      final value =
                          ((_controller.value + delay) % 1.0);
                      final opacity = (value < 0.5)
                          ? 0.3 + (value * 1.4)
                          : 1.0 - ((value - 0.5) * 1.4);
                      return Padding(
                        padding:
                            const EdgeInsets.symmetric(horizontal: 1),
                        child: Opacity(
                          opacity: opacity.clamp(0.3, 1.0),
                          child: Container(
                            width: 6,
                            height: 6,
                            decoration: BoxDecoration(
                              color: Colors.tealAccent.withOpacity(0.7),
                              shape: BoxShape.circle,
                            ),
                          ),
                        ),
                      );
                    }),
                  );
                },
              ),
            ],
          ),
        ),
      ],
    );
  }
}

/// Animated pulsing dot used as a recording indicator.
class _PulsingDot extends StatefulWidget {
  const _PulsingDot({required this.color});
  final Color color;

  @override
  State<_PulsingDot> createState() => _PulsingDotState();
}

class _PulsingDotState extends State<_PulsingDot>
    with SingleTickerProviderStateMixin {
  late AnimationController _controller;

  @override
  void initState() {
    super.initState();
    _controller = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 800),
    )..repeat(reverse: true);
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return FadeTransition(
      opacity: Tween<double>(begin: 0.3, end: 1.0).animate(_controller),
      child: Container(
        width: 10,
        height: 10,
        decoration: BoxDecoration(
          color: widget.color,
          shape: BoxShape.circle,
        ),
      ),
    );
  }
}
