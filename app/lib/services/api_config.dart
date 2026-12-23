/// Base API configuration for Hermione backend.
/// Configure for production/staging using Dart compile-time defines:
///   flutter build apk --dart-define=API_BASE_URL=https://hermione.example.com --dart-define=WS_BASE_URL=wss://hermione.example.com
class ApiConfig {
  /// Base URL for the REST API.
  /// Defaults to Android emulator localhost (http://10.0.2.2:8000).
  static const String baseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'http://10.0.2.2:8000',
  );

  /// WebSocket URL for real-time communication.
  /// Defaults to Android emulator localhost (ws://10.0.2.2:8000).
  static const String wsUrl = String.fromEnvironment(
    'WS_BASE_URL',
    defaultValue: 'ws://10.0.2.2:8000',
  );

  // API paths
  static const String registerPath = '/api/v1/auth/register';
  static const String loginPath = '/api/v1/auth/login';
  static const String refreshPath = '/api/v1/auth/refresh';
  static const String messagePath = '/api/v1/conversation/message';
  static const String attachmentPath = '/api/v1/conversation/attachment';
  static const String wsPath = '/api/v1/conversation/ws';
  static const String transcribePath = '/api/v1/voice/transcribe';
  static const String synthesizePath = '/api/v1/voice/synthesize';
  static const String devicesPath = '/api/v1/devices/';
  static const String deviceCommandPath = '/api/v1/devices/command';
  static const String deviceDiscoverPath = '/api/v1/devices/discover';

  // Conversation history
  static const String historyPath = '/api/v1/conversation/history';
  static const String conversationSearchPath = '/api/v1/conversation/search';

  // Routines
  static const String routinesPath = '/api/v1/routines/';

  /// Returns the path for a specific routine by ID.
  static String routinePath(String id) => '/api/v1/routines/$id';

  /// Returns the path to toggle a routine's active state.
  static String routineTogglePath(String id) => '/api/v1/routines/$id/toggle';

  // Notifications
  static const String notificationRegisterPath =
      '/api/v1/notifications/register';
  static const String notificationPreferencesPath =
      '/api/v1/notifications/preferences';

  // Personal assistant (Tasks, Reminders, Notes/Lists)
  static const String tasksPath = '/api/v1/tasks';
  static String taskPath(String id) => '/api/v1/tasks/$id';
  static String taskCompletePath(String id) => '/api/v1/tasks/$id/complete';

  static const String remindersPath = '/api/v1/reminders';
  static String reminderPath(String id) => '/api/v1/reminders/$id';
  static String reminderSnoozePath(String id) => '/api/v1/reminders/$id/snooze';

  static const String notesPath = '/api/v1/notes';
  static String notePath(String id) => '/api/v1/notes/$id';
  static String noteItemsPath(String id) => '/api/v1/notes/$id/items';

  // Long-term personal memories
  static const String memoriesPath = '/api/v1/memories';
  static String memoryPath(String id) => '/api/v1/memories/$id';

  // Human-in-the-loop approvals & action audit
  static const String approvalsPath = '/api/v1/actions/approvals';
  static String approveActionPath(String id) =>
      '/api/v1/actions/approvals/$id/approve';
  static String rejectActionPath(String id) =>
      '/api/v1/actions/approvals/$id/reject';
  static const String actionAuditPath = '/api/v1/actions/audit';

  // Integrations (Google Calendar/Gmail, Telegram) & Proactive Briefing
  static const String googleStatusPath = '/api/v1/integrations/google/status';
  static const String googleConnectPath = '/api/v1/integrations/google/connect';
  static const String googleDisconnectPath =
      '/api/v1/integrations/google/disconnect';

  static const String telegramStatusPath =
      '/api/v1/integrations/telegram/status';
  static const String telegramLinkCodePath =
      '/api/v1/integrations/telegram/link-code';
  static const String telegramTestPath = '/api/v1/integrations/telegram/test';
  static const String telegramDisconnectPath =
      '/api/v1/integrations/telegram/disconnect';

  static const String morningBriefingPath = '/api/v1/routines/morning-briefing';
  static const String morningBriefingRunNowPath =
      '/api/v1/routines/morning-briefing/run-now';

  // Self-training Knowledge Base (RAG)
  static const String knowledgePath = '/api/v1/knowledge';
  static const String knowledgeLearnUrlPath = '/api/v1/knowledge/learn-url';
  static String knowledgeSourcePath(String id) => '/api/v1/knowledge/$id';
}
