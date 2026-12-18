import 'dart:async';
import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:image_picker/image_picker.dart';

import '../helpers/personality_mode_helper.dart';
import '../models/chat_message.dart';
import '../providers/auth_provider.dart';
import '../providers/chat_provider.dart';
import '../providers/voice_provider.dart';
import '../services/websocket_service.dart' show WebSocketConnectionState;
import '../theme/hermione_theme.dart';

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

  /// Currently selected photo or file waiting to be sent.
  _PendingAttachment? _pendingAttachment;

  final ImagePicker _imagePicker = ImagePicker();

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

  /// Whether the current text input or attachment is valid for sending.
  bool get _isMessageValid {
    final text = _textController.text.trim();
    if (_pendingAttachment != null) {
      return text.length <= 2000;
    }
    return text.isNotEmpty && text.length <= 2000;
  }

  void _sendMessage() {
    final text = _textController.text.trim();
    if (!_isMessageValid) return;

    final attachment = _pendingAttachment;
    if (attachment != null) {
      setState(() => _pendingAttachment = null);
      _textController.clear();
      ref.read(chatProvider.notifier).sendMessageWithAttachment(
            bytes: attachment.bytes,
            filename: attachment.filename,
            attachmentType: attachment.attachmentType,
            caption: text,
          );
      _scrollToBottom();
      return;
    }

    ref.read(chatProvider.notifier).sendMessage(text);
    _textController.clear();
    _scrollToBottom();
  }

  String _classifyAttachmentType(String filename) {
    final lower = filename.toLowerCase();
    if (lower.endsWith('.jpg') ||
        lower.endsWith('.jpeg') ||
        lower.endsWith('.png') ||
        lower.endsWith('.webp') ||
        lower.endsWith('.gif')) {
      return 'image';
    }
    if (lower.endsWith('.pdf')) return 'pdf';
    if (lower.endsWith('.xlsx') ||
        lower.endsWith('.xlsm') ||
        lower.endsWith('.csv') ||
        lower.endsWith('.tsv')) {
      return 'spreadsheet';
    }
    return 'document';
  }

  Future<void> _pickImage(ImageSource source) async {
    try {
      final picked = await _imagePicker.pickImage(
        source: source,
        maxWidth: 1600,
        maxHeight: 1600,
        imageQuality: 85,
      );
      if (picked == null) return;
      final bytes = await picked.readAsBytes();
      final name = picked.name.isNotEmpty
          ? picked.name
          : 'foto_${DateTime.now().millisecondsSinceEpoch}.jpg';
      if (!mounted) return;
      setState(() {
        _pendingAttachment = _PendingAttachment(
          bytes: bytes,
          filename: name,
          attachmentType: 'image',
        );
      });
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Não foi possível acessar a câmera/imagem: $e'),
          backgroundColor: Colors.red.shade700,
          behavior: SnackBarBehavior.floating,
        ),
      );
    }
  }

  Future<void> _pickDocument() async {
    try {
      final result = await FilePicker.platform.pickFiles(
        type: FileType.custom,
        allowedExtensions: const [
          'pdf',
          'xlsx',
          'xlsm',
          'csv',
          'tsv',
          'txt',
          'md',
          'json',
          'jpg',
          'jpeg',
          'png',
          'webp',
        ],
        withData: true,
      );
      if (result == null || result.files.isEmpty) return;
      final file = result.files.first;
      final bytes = file.bytes;
      if (bytes == null || bytes.isEmpty) {
        if (!mounted) return;
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: const Text('Não foi possível ler o arquivo selecionado.'),
            backgroundColor: Colors.red.shade700,
            behavior: SnackBarBehavior.floating,
          ),
        );
        return;
      }
      if (!mounted) return;
      setState(() {
        _pendingAttachment = _PendingAttachment(
          bytes: bytes,
          filename: file.name,
          attachmentType: _classifyAttachmentType(file.name),
        );
      });
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Erro ao selecionar arquivo: $e'),
          backgroundColor: Colors.red.shade700,
          behavior: SnackBarBehavior.floating,
        ),
      );
    }
  }

  void _showAttachmentOptions() {
    showModalBottomSheet<void>(
      context: context,
      builder: (ctx) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: const Icon(Icons.camera_alt, color: Colors.tealAccent),
              title: const Text('Tirar foto com a câmera'),
              subtitle: const Text('Pratos, rótulos nutricionais ou exames'),
              onTap: () {
                Navigator.pop(ctx);
                _pickImage(ImageSource.camera);
              },
            ),
            ListTile(
              leading: const Icon(Icons.photo_library, color: Colors.tealAccent),
              title: const Text('Escolher foto da galeria'),
              onTap: () {
                Navigator.pop(ctx);
                _pickImage(ImageSource.gallery);
              },
            ),
            ListTile(
              leading: const Icon(Icons.description, color: Colors.tealAccent),
              title: const Text('Anexar PDF, planilha ou texto'),
              subtitle: const Text('PDF, Excel (.xlsx), CSV, TXT, JSON'),
              onTap: () {
                Navigator.pop(ctx);
                _pickDocument();
              },
            ),
          ],
        ),
      ),
    );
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
          child: Container(
            key: ValueKey(chatState.personalityMode),
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 5),
            decoration: BoxDecoration(
              color: HermioneColors.accentSecondary.withOpacity(0.14),
              borderRadius: BorderRadius.circular(20),
              border: Border.all(
                color: HermioneColors.accentSecondary.withOpacity(0.45),
              ),
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  modeDisplay.emoji,
                  style: const TextStyle(fontSize: 16),
                ),
                const SizedBox(width: 6),
                Text(
                  modeDisplay.text,
                  style: const TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w600,
                    color: HermioneColors.accentSecondary,
                  ),
                ),
              ],
            ),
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
                        message: chatState.messages[index],
                        resolvingApprovalIds: chatState.resolvingApprovalIds,
                        onApprovalDecision: (approvalId, approve) {
                          ref
                              .read(chatProvider.notifier)
                              .decideApproval(approvalId, approve: approve);
                        },
                      );
                    },
                  ),
          ),

          // Live agent tool steps while streaming a response
          if (chatState.liveToolSteps.isNotEmpty)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 4, 16, 2),
              child: AgentToolStepsBar(
                toolSteps: chatState.liveToolSteps,
                isLive: true,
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
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
      decoration: const BoxDecoration(
        color: HermioneColors.bgSurface,
        border: Border(
          top: BorderSide(color: HermioneColors.borderSubtle, width: 1),
        ),
      ),
      child: SafeArea(
        top: false,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            if (_pendingAttachment != null)
              Container(
                margin: const EdgeInsets.only(bottom: 8),
                padding:
                    const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                decoration: BoxDecoration(
                  color: HermioneColors.bgCard,
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: HermioneColors.borderSubtle),
                ),
                child: Row(
                  children: [
                    if (_pendingAttachment!.attachmentType == 'image')
                      ClipRRect(
                        borderRadius: BorderRadius.circular(6),
                        child: Image.memory(
                          _pendingAttachment!.bytes,
                          width: 40,
                          height: 40,
                          fit: BoxFit.cover,
                        ),
                      )
                    else
                      Icon(
                        _pendingAttachment!.attachmentType == 'pdf'
                            ? Icons.picture_as_pdf
                            : _pendingAttachment!.attachmentType ==
                                    'spreadsheet'
                                ? Icons.table_chart
                                : Icons.insert_drive_file,
                        color: HermioneColors.accentPrimary,
                        size: 28,
                      ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            _pendingAttachment!.filename,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                              fontSize: 13,
                              fontWeight: FontWeight.w500,
                              color: HermioneColors.textPrimary,
                            ),
                          ),
                          Text(
                            '${(_pendingAttachment!.bytes.length / 1024).toStringAsFixed(1)} KB',
                            style: const TextStyle(
                              fontSize: 11,
                              color: HermioneColors.textSecondary,
                            ),
                          ),
                        ],
                      ),
                    ),
                    IconButton(
                      onPressed: () =>
                          setState(() => _pendingAttachment = null),
                      icon: const Icon(Icons.close, size: 18),
                      tooltip: 'Remover anexo',
                      padding: EdgeInsets.zero,
                      constraints:
                          const BoxConstraints(minWidth: 32, minHeight: 32),
                    ),
                  ],
                ),
              ),
            Row(
              crossAxisAlignment: CrossAxisAlignment.center,
              children: [
                // File attachment button (PDF, spreadsheets, gallery, text)
                IconButton(
                  key: const Key('composer_attach_button'),
                  onPressed:
                      (isLoading || isRecording) ? null : _showAttachmentOptions,
                  icon: const Icon(
                    Icons.attach_file,
                    size: 20,
                    color: HermioneColors.textSecondary,
                  ),
                  tooltip: 'Anexar arquivo',
                  padding: const EdgeInsets.all(8),
                  constraints:
                      const BoxConstraints(minWidth: 40, minHeight: 40),
                ),
                // Camera direct capture button
                IconButton(
                  key: const Key('composer_camera_button'),
                  onPressed: (isLoading || isRecording)
                      ? null
                      : () => _pickImage(ImageSource.camera),
                  icon: const Icon(
                    Icons.camera_alt_outlined,
                    size: 20,
                    color: HermioneColors.textSecondary,
                  ),
                  tooltip: 'Tirar foto',
                  padding: const EdgeInsets.all(8),
                  constraints:
                      const BoxConstraints(minWidth: 40, minHeight: 40),
                ),
                const SizedBox(width: 6),
                // Text input (RF-01: aligned cleanly without clipped overlapping icon)
                Expanded(
                  child: TextField(
                    controller: _textController,
                    enabled: !isLoading && !isRecording,
                    maxLines: 4,
                    minLines: 1,
                    maxLength: 2000,
                    style: const TextStyle(
                      color: HermioneColors.textPrimary,
                      fontSize: 15,
                    ),
                    textCapitalization: TextCapitalization.sentences,
                    decoration: InputDecoration(
                      hintText: isRecording
                          ? 'Gravando áudio...'
                          : 'Digite uma mensagem...',
                      hintStyle: const TextStyle(
                        color: HermioneColors.textSecondary,
                      ),
                      counterText: '',
                      filled: true,
                      fillColor: HermioneColors.bgCard,
                      contentPadding: const EdgeInsets.symmetric(
                        horizontal: 16,
                        vertical: 12,
                      ),
                      border: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(16),
                        borderSide: const BorderSide(
                          color: HermioneColors.borderSubtle,
                          width: 1,
                        ),
                      ),
                      enabledBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(16),
                        borderSide: const BorderSide(
                          color: HermioneColors.borderSubtle,
                          width: 1,
                        ),
                      ),
                      focusedBorder: OutlineInputBorder(
                        borderRadius: BorderRadius.circular(16),
                        borderSide: const BorderSide(
                          color: HermioneColors.accentPrimary,
                          width: 1.5,
                        ),
                      ),
                    ),
                    textInputAction: TextInputAction.send,
                    onSubmitted: (_) => _sendMessage(),
                  ),
                ),
                const SizedBox(width: 6),
                // Microphone button — press-and-hold >= 500ms, cleanly aligned (RF-01)
                Tooltip(
                  message: isRecording
                      ? 'Solte para enviar áudio'
                      : 'Segure para gravar áudio',
                  child: GestureDetector(
                    key: const Key('composer_mic_button'),
                    onLongPressStart: (isLoading ||
                            voiceState.isProcessing ||
                            voiceState.isPlaying)
                        ? null
                        : _onMicLongPressStart,
                    onLongPressEnd: (isLoading ||
                            voiceState.isProcessing ||
                            voiceState.isPlaying)
                        ? null
                        : _onMicLongPressEnd,
                    child: AnimatedContainer(
                      duration: const Duration(milliseconds: 200),
                      width: 40,
                      height: 40,
                      decoration: BoxDecoration(
                        color: isRecording
                            ? Colors.red.shade600
                            : HermioneColors.bgCard,
                        borderRadius: BorderRadius.circular(12),
                        border: Border.all(
                          color: isRecording
                              ? Colors.redAccent
                              : HermioneColors.borderSubtle,
                          width: 1,
                        ),
                      ),
                      child: Icon(
                        isRecording ? Icons.stop : Icons.mic_none,
                        color: isRecording
                            ? Colors.white
                            : HermioneColors.textSecondary,
                        size: 20,
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 6),
                // Send button — disabled when message invalid
                IconButton.filled(
                  key: const Key('composer_send_button'),
                  onPressed:
                      (isLoading || isRecording || !_isMessageValid)
                          ? null
                          : _sendMessage,
                  style: IconButton.styleFrom(
                    backgroundColor: HermioneColors.accentPrimary,
                    foregroundColor: const Color(0xFF0A1418),
                    disabledBackgroundColor: HermioneColors.bgCard,
                    disabledForegroundColor:
                        HermioneColors.textSecondary.withOpacity(0.5),
                    minimumSize: const Size(40, 40),
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(12),
                    ),
                  ),
                  icon: const Icon(Icons.send_rounded, size: 19),
                  tooltip: 'Enviar',
                ),
              ],
            ),
            if (_charCount > 1500)
              Align(
                alignment: Alignment.centerRight,
                child: Padding(
                  padding: const EdgeInsets.only(top: 4, right: 4),
                  child: Text(
                    '$_charCount/2000',
                    style: TextStyle(
                      color: isOverLimit
                          ? Colors.redAccent
                          : HermioneColors.textSecondary,
                      fontSize: 11,
                    ),
                  ),
                ),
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
  const _MessageBubble({
    required this.message,
    this.resolvingApprovalIds = const {},
    this.onApprovalDecision,
  });

  final ChatMessage message;
  final Set<String> resolvingApprovalIds;
  final void Function(String approvalId, bool approve)? onApprovalDecision;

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
                backgroundColor: HermioneColors.bgCard,
                child: const Icon(
                  Icons.assistant,
                  size: 16,
                  color: HermioneColors.accentPrimary,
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
                    ? HermioneColors.accentPrimary.withOpacity(0.14)
                    : HermioneColors.bgCard,
                border: Border.all(
                  color: isUser
                      ? HermioneColors.accentPrimary.withOpacity(0.35)
                      : HermioneColors.borderSubtle,
                  width: 1,
                ),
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
                  if (message.attachmentBytes != null &&
                      message.attachmentType == 'image')
                    Padding(
                      padding: const EdgeInsets.only(bottom: 8),
                      child: ClipRRect(
                        borderRadius: BorderRadius.circular(10),
                        child: Image.memory(
                          message.attachmentBytes!,
                          width: 200,
                          height: 160,
                          fit: BoxFit.cover,
                        ),
                      ),
                    ),
                  if (message.attachmentName != null)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 6),
                      child: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Icon(
                            message.attachmentType == 'image'
                                ? Icons.image
                                : message.attachmentType == 'pdf'
                                    ? Icons.picture_as_pdf
                                    : message.attachmentType == 'spreadsheet'
                                        ? Icons.table_chart
                                        : Icons.attach_file,
                            size: 14,
                            color: isUser ? Colors.tealAccent : Colors.white70,
                          ),
                          const SizedBox(width: 4),
                          Flexible(
                            child: Text(
                              message.attachmentName!,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                color: isUser
                                    ? Colors.tealAccent.withOpacity(0.9)
                                    : Colors.white70,
                                fontSize: 12,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  if (!isUser && message.toolCalls.isNotEmpty)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 8),
                      child: AgentToolStepsBar(toolSteps: message.toolCalls),
                    ),
                  Text(
                    message.content,
                    style: const TextStyle(
                      color: HermioneColors.textPrimary,
                      fontSize: 15,
                      height: 1.45,
                    ),
                  ),
                  if (!isUser && message.pendingApprovals.isNotEmpty) ...[
                    const SizedBox(height: 10),
                    for (final approval in message.pendingApprovals)
                      Padding(
                        padding: const EdgeInsets.only(bottom: 6),
                        child: ApprovalActionCard(
                          approval: approval,
                          isResolving: resolvingApprovalIds
                              .contains(approval['id']?.toString() ?? ''),
                          onDecision: onApprovalDecision,
                        ),
                      ),
                  ],
                  const SizedBox(height: 4),
                  Text(
                    _formatTimestamp(message.timestamp),
                    style: TextStyle(
                      color: isUser
                          ? HermioneColors.accentPrimary.withOpacity(0.75)
                          : HermioneColors.textSecondary,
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

/// Visual chips summarizing each tool/action executed by Hermione
/// (both live during WebSocket streaming and persisted inside assistant bubbles).
class AgentToolStepsBar extends StatefulWidget {
  const AgentToolStepsBar({
    super.key,
    required this.toolSteps,
    this.isLive = false,
  });

  final List<Map<String, dynamic>> toolSteps;
  final bool isLive;

  @override
  State<AgentToolStepsBar> createState() => _AgentToolStepsBarState();
}

class _AgentToolStepsBarState extends State<AgentToolStepsBar> {
  bool _expanded = false;

  String _emojiForStep(Map<String, dynamic> step) {
    final status = step['status']?.toString() ?? 'success';
    if (status == 'running') return '⏳';
    if (status == 'error' || status == 'failed') return '⚠️';

    final category = (step['category'] ?? '').toString().toLowerCase();
    final name = (step['tool_name'] ?? step['name'] ?? '').toString().toLowerCase();
    if (category == 'calendar' || name.contains('evento')) return '📅';
    if (category == 'gmail' || name.contains('email')) return '📧';
    if (category == 'memory' || name.contains('memoria')) return '🧠';
    if (category == 'knowledge' ||
        name.contains('aprender') ||
        name.contains('conhecimento')) {
      return '📚';
    }
    if (category == 'productivity' ||
        name.contains('task') ||
        name.contains('reminder') ||
        name.contains('note')) {
      return '✅';
    }
    if (category == 'iot' || name.contains('iot') || name.contains('device')) {
      return '🏠';
    }
    if (category == 'nutrition' || name.contains('food') || name.contains('meal')) {
      return '🥗';
    }
    if (category == 'search' || name.contains('search')) return '🔍';
    if (category == 'proactive' || name.contains('briefing')) return '☀️';
    return '⚡';
  }

  String _labelForStep(Map<String, dynamic> step) {
    final display = (step['display_name'] ?? step['tool_name'] ?? step['name'] ?? 'Ação')
        .toString()
        .trim();
    final status = step['status']?.toString() ?? 'success';
    final duration = step['duration_ms'];
    if (status == 'running') {
      return '$display...';
    }
    if (duration is num && duration > 0) {
      return '$display (${duration.round()}ms)';
    }
    return display;
  }

  @override
  Widget build(BuildContext context) {
    if (widget.toolSteps.isEmpty) return const SizedBox.shrink();

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Wrap(
          spacing: 6,
          runSpacing: 6,
          children: [
            for (final step in widget.toolSteps)
              InkWell(
                onTap: widget.isLive
                    ? null
                    : () => setState(() => _expanded = !_expanded),
                borderRadius: BorderRadius.circular(14),
                child: Container(
                  padding:
                      const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                  decoration: BoxDecoration(
                    color: (step['status'] == 'running')
                        ? Colors.tealAccent.withOpacity(0.16)
                        : (step['status'] == 'error' ||
                                step['status'] == 'failed')
                            ? Colors.orange.shade900.withOpacity(0.35)
                            : Colors.black26,
                    borderRadius: BorderRadius.circular(14),
                    border: Border.all(
                      color: (step['status'] == 'running')
                          ? Colors.tealAccent.withOpacity(0.6)
                          : (step['status'] == 'error' ||
                                  step['status'] == 'failed')
                              ? Colors.orangeAccent.withOpacity(0.6)
                              : Colors.tealAccent.withOpacity(0.28),
                    ),
                  ),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(
                        _emojiForStep(step),
                        style: const TextStyle(fontSize: 12),
                      ),
                      const SizedBox(width: 4),
                      Flexible(
                        child: Text(
                          _labelForStep(step),
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            color: (step['status'] == 'running')
                                ? Colors.tealAccent
                                : Colors.white70,
                            fontSize: 11,
                            fontWeight: FontWeight.w500,
                          ),
                        ),
                      ),
                      if (!widget.isLive) ...[
                        const SizedBox(width: 2),
                        Icon(
                          _expanded ? Icons.expand_less : Icons.expand_more,
                          size: 13,
                          color: Colors.white38,
                        ),
                      ],
                    ],
                  ),
                ),
              ),
          ],
        ),
        if (_expanded && !widget.isLive) ...[
          const SizedBox(height: 6),
          Container(
            width: double.infinity,
            padding: const EdgeInsets.all(8),
            decoration: BoxDecoration(
              color: Colors.black26,
              borderRadius: BorderRadius.circular(8),
              border: Border.all(color: Colors.white12),
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                for (final step in widget.toolSteps)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 4),
                    child: Text(
                      '• ${step['display_name'] ?? step['tool_name'] ?? 'tool'}'
                      ' [${step['risk_level'] ?? 'read'}] — ${step['status'] ?? 'success'}',
                      style: const TextStyle(
                        color: Colors.white60,
                        fontSize: 11,
                      ),
                    ),
                  ),
              ],
            ),
          ),
        ],
      ],
    );
  }
}

/// Interactive Human-in-the-Loop confirmation card rendered inside assistant messages
/// whenever Hermione pauses an external action (e.g. sending e-mail, cancelling event).
class ApprovalActionCard extends StatelessWidget {
  const ApprovalActionCard({
    super.key,
    required this.approval,
    this.isResolving = false,
    this.onDecision,
  });

  final Map<String, dynamic> approval;
  final bool isResolving;
  final void Function(String approvalId, bool approve)? onDecision;

  @override
  Widget build(BuildContext context) {
    final approvalId = approval['id']?.toString() ?? '';
    final displayName =
        approval['display_name']?.toString() ?? approval['tool_name']?.toString() ?? 'Ação externa';
    final summary = approval['summary']?.toString() ?? '';
    final status = approval['status']?.toString() ?? 'pending';
    final isPending = status == 'pending';

    final Color borderColor;
    final Color bgColor;
    if (status == 'executed') {
      borderColor = Colors.greenAccent.shade400;
      bgColor = Colors.green.shade900.withOpacity(0.28);
    } else if (status == 'rejected') {
      borderColor = Colors.grey.shade500;
      bgColor = Colors.grey.shade900.withOpacity(0.45);
    } else if (status == 'failed') {
      borderColor = Colors.orangeAccent;
      bgColor = Colors.orange.shade900.withOpacity(0.28);
    } else {
      borderColor = Colors.amber.shade400;
      bgColor = Colors.amber.shade900.withOpacity(0.22);
    }

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: bgColor,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: borderColor.withOpacity(0.75), width: 1.2),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(
                isPending
                    ? Icons.shield_outlined
                    : status == 'executed'
                        ? Icons.check_circle_outline
                        : status == 'rejected'
                            ? Icons.cancel_outlined
                            : Icons.warning_amber_rounded,
                size: 18,
                color: borderColor,
              ),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  displayName,
                  style: TextStyle(
                    color: borderColor,
                    fontWeight: FontWeight.w700,
                    fontSize: 13,
                  ),
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                decoration: BoxDecoration(
                  color: borderColor.withOpacity(0.18),
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Text(
                  'Ação externa',
                  style: TextStyle(
                    color: borderColor,
                    fontSize: 10,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            ],
          ),
          if (summary.isNotEmpty) ...[
            const SizedBox(height: 6),
            Text(
              summary,
              style: const TextStyle(
                color: Colors.white,
                fontSize: 13,
                height: 1.35,
              ),
            ),
          ],
          const SizedBox(height: 10),
          if (isPending)
            Row(
              children: [
                Expanded(
                  child: OutlinedButton.icon(
                    key: Key('reject_btn_$approvalId'),
                    onPressed: (isResolving || onDecision == null || approvalId.isEmpty)
                        ? null
                        : () => onDecision!(approvalId, false),
                    icon: const Icon(Icons.close, size: 16),
                    label: const Text('Cancelar'),
                    style: OutlinedButton.styleFrom(
                      foregroundColor: Colors.redAccent.shade100,
                      side: BorderSide(color: Colors.redAccent.shade100.withOpacity(0.6)),
                      padding: const EdgeInsets.symmetric(vertical: 8),
                    ),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: FilledButton.icon(
                    key: Key('approve_btn_$approvalId'),
                    onPressed: (isResolving || onDecision == null || approvalId.isEmpty)
                        ? null
                        : () => onDecision!(approvalId, true),
                    icon: isResolving
                        ? const SizedBox(
                            width: 14,
                            height: 14,
                            child: CircularProgressIndicator(
                              strokeWidth: 2,
                              color: Colors.black,
                            ),
                          )
                        : const Icon(Icons.check, size: 16),
                    label: Text(isResolving ? 'Executando...' : 'Confirmar'),
                    style: FilledButton.styleFrom(
                      backgroundColor: Colors.tealAccent.shade400,
                      foregroundColor: Colors.black,
                      padding: const EdgeInsets.symmetric(vertical: 8),
                    ),
                  ),
                ),
              ],
            )
          else
            Text(
              status == 'executed'
                  ? '✅ Confirmada e executada'
                  : status == 'rejected'
                      ? '❌ Cancelada pelo usuário'
                      : '⚠️ Falhou ao executar',
              style: TextStyle(
                color: borderColor,
                fontSize: 12,
                fontWeight: FontWeight.w600,
              ),
            ),
        ],
      ),
    );
  }
}

/// Holds a photo or document picked by the user before sending.
class _PendingAttachment {
  const _PendingAttachment({
    required this.bytes,
    required this.filename,
    required this.attachmentType,
  });

  final Uint8List bytes;
  final String filename;
  final String attachmentType;
}
