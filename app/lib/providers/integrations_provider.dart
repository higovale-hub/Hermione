import 'package:dio/dio.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:Hermione_app/main.dart';
import 'package:Hermione_app/services/api_config.dart';

class GoogleIntegrationInfo {
  final bool connected;
  final bool configured;
  final String? accountEmail;
  final List<String> scopes;

  const GoogleIntegrationInfo({
    this.connected = false,
    this.configured = false,
    this.accountEmail,
    this.scopes = const [],
  });

  factory GoogleIntegrationInfo.fromJson(Map<String, dynamic> json) {
    final rawScopes = json['scopes'];
    return GoogleIntegrationInfo(
      connected: json['connected'] == true,
      configured: json['configured'] == true || json['oauth_configured'] == true,
      accountEmail: json['account_email']?.toString(),
      scopes: rawScopes is List
          ? rawScopes.map((e) => e.toString()).toList()
          : const [],
    );
  }
}

class TelegramIntegrationInfo {
  final bool connected;
  final bool botConfigured;
  final String? chatId;
  final String? username;

  const TelegramIntegrationInfo({
    this.connected = false,
    this.botConfigured = false,
    this.chatId,
    this.username,
  });

  factory TelegramIntegrationInfo.fromJson(Map<String, dynamic> json) {
    return TelegramIntegrationInfo(
      connected: json['connected'] == true,
      botConfigured: json['bot_configured'] == true,
      chatId: json['chat_id']?.toString(),
      username: json['username']?.toString(),
    );
  }
}

class MorningBriefingInfo {
  final bool configured;
  final bool isActive;
  final String time;
  final String city;

  const MorningBriefingInfo({
    this.configured = false,
    this.isActive = true,
    this.time = '07:30',
    this.city = 'Rio de Janeiro',
  });
}

class ActionAuditItem {
  final String id;
  final String toolName;
  final String displayName;
  final String riskLevel;
  final String status;
  final String resultPreview;
  final int durationMs;
  final String? createdAt;

  const ActionAuditItem({
    required this.id,
    required this.toolName,
    required this.displayName,
    required this.riskLevel,
    required this.status,
    this.resultPreview = '',
    this.durationMs = 0,
    this.createdAt,
  });

  factory ActionAuditItem.fromJson(Map<String, dynamic> json) {
    return ActionAuditItem(
      id: json['id']?.toString() ?? '',
      toolName: json['tool_name']?.toString() ?? '',
      displayName:
          json['display_name']?.toString() ?? json['tool_name']?.toString() ?? '',
      riskLevel: json['risk_level']?.toString() ?? 'read',
      status: json['status']?.toString() ?? 'success',
      resultPreview: json['result_preview']?.toString() ?? '',
      durationMs: (json['duration_ms'] as num?)?.toInt() ?? 0,
      createdAt: json['created_at']?.toString(),
    );
  }
}

class KnowledgeSourceItem {
  final String id;
  final String title;
  final String topic;
  final String sourceType;
  final String? sourceUrl;
  final int chunkCount;

  const KnowledgeSourceItem({
    required this.id,
    required this.title,
    required this.topic,
    this.sourceType = 'url',
    this.sourceUrl,
    this.chunkCount = 0,
  });

  factory KnowledgeSourceItem.fromJson(Map<String, dynamic> json) {
    return KnowledgeSourceItem(
      id: json['id']?.toString() ?? '',
      title: json['title']?.toString() ?? 'Fonte',
      topic: json['topic']?.toString() ?? 'geral',
      sourceType: json['source_type']?.toString() ?? 'url',
      sourceUrl: json['source_url']?.toString(),
      chunkCount: (json['chunk_count'] as num?)?.toInt() ?? 0,
    );
  }
}

class IntegrationsState {
  final GoogleIntegrationInfo google;
  final TelegramIntegrationInfo telegram;
  final MorningBriefingInfo briefing;
  final List<ActionAuditItem> auditLogs;
  final List<KnowledgeSourceItem> knowledgeSources;
  final int memoriesCount;
  final String? telegramLinkCode;
  final String? googleAuthorizeUrl;
  final String? lastBriefingPreview;
  final bool isLoading;
  final bool isBusy;
  final String? statusMessage;
  final String? error;

  const IntegrationsState({
    this.google = const GoogleIntegrationInfo(),
    this.telegram = const TelegramIntegrationInfo(),
    this.briefing = const MorningBriefingInfo(),
    this.auditLogs = const [],
    this.knowledgeSources = const [],
    this.memoriesCount = 0,
    this.telegramLinkCode,
    this.googleAuthorizeUrl,
    this.lastBriefingPreview,
    this.isLoading = false,
    this.isBusy = false,
    this.statusMessage,
    this.error,
  });

  IntegrationsState copyWith({
    GoogleIntegrationInfo? google,
    TelegramIntegrationInfo? telegram,
    MorningBriefingInfo? briefing,
    List<ActionAuditItem>? auditLogs,
    List<KnowledgeSourceItem>? knowledgeSources,
    int? memoriesCount,
    String? telegramLinkCode,
    String? googleAuthorizeUrl,
    String? lastBriefingPreview,
    bool? isLoading,
    bool? isBusy,
    String? statusMessage,
    String? error,
  }) {
    return IntegrationsState(
      google: google ?? this.google,
      telegram: telegram ?? this.telegram,
      briefing: briefing ?? this.briefing,
      auditLogs: auditLogs ?? this.auditLogs,
      knowledgeSources: knowledgeSources ?? this.knowledgeSources,
      memoriesCount: memoriesCount ?? this.memoriesCount,
      telegramLinkCode: telegramLinkCode ?? this.telegramLinkCode,
      googleAuthorizeUrl: googleAuthorizeUrl ?? this.googleAuthorizeUrl,
      lastBriefingPreview: lastBriefingPreview ?? this.lastBriefingPreview,
      isLoading: isLoading ?? this.isLoading,
      isBusy: isBusy ?? this.isBusy,
      statusMessage: statusMessage,
      error: error,
    );
  }
}

class IntegrationsNotifier extends StateNotifier<IntegrationsState> {
  final Dio _dio;

  IntegrationsNotifier(this._dio) : super(const IntegrationsState());

  Future<void> refresh() async {
    state = state.copyWith(isLoading: true, error: null, statusMessage: null);
    GoogleIntegrationInfo google = state.google;
    TelegramIntegrationInfo telegram = state.telegram;
    MorningBriefingInfo briefing = state.briefing;
    List<ActionAuditItem> logs = state.auditLogs;
    List<KnowledgeSourceItem> knowledge = state.knowledgeSources;
    int memCount = state.memoriesCount;

    try {
      final results = await Future.wait([
        _dio.get(ApiConfig.googleStatusPath).catchError((_) => Response(
            requestOptions: RequestOptions(path: ApiConfig.googleStatusPath),
            data: const <String, dynamic>{})),
        _dio.get(ApiConfig.telegramStatusPath).catchError((_) => Response(
            requestOptions: RequestOptions(path: ApiConfig.telegramStatusPath),
            data: const <String, dynamic>{})),
        _dio.get(ApiConfig.routinesPath).catchError((_) => Response(
            requestOptions: RequestOptions(path: ApiConfig.routinesPath),
            data: const <dynamic>[])),
        _dio.get(ApiConfig.actionAuditPath, queryParameters: {'limit': 25}).catchError(
            (_) => Response(
                requestOptions: RequestOptions(path: ApiConfig.actionAuditPath),
                data: const {'logs': <dynamic>[]})),
        _dio.get(ApiConfig.memoriesPath).catchError((_) => Response(
            requestOptions: RequestOptions(path: ApiConfig.memoriesPath),
            data: const <dynamic>[])),
        _dio.get(ApiConfig.knowledgePath).catchError((_) => Response(
            requestOptions: RequestOptions(path: ApiConfig.knowledgePath),
            data: const {'sources': <dynamic>[]})),
      ]);

      if (results[0].data is Map) {
        google = GoogleIntegrationInfo.fromJson(
          Map<String, dynamic>.from(results[0].data as Map),
        );
      }
      if (results[1].data is Map) {
        telegram = TelegramIntegrationInfo.fromJson(
          Map<String, dynamic>.from(results[1].data as Map),
        );
      }
      if (results[2].data is List) {
        for (final r in results[2].data as List) {
          if (r is Map && r['name'] == 'Briefing Matinal') {
            final trigger = r['trigger'] is Map
                ? Map<String, dynamic>.from(r['trigger'] as Map)
                : <String, dynamic>{};
            final actions = r['actions'] is List ? r['actions'] as List : const [];
            String city = 'Rio de Janeiro';
            if (actions.isNotEmpty && actions.first is Map) {
              city = (actions.first as Map)['city']?.toString() ?? city;
            }
            briefing = MorningBriefingInfo(
              configured: true,
              isActive: r['is_active'] != false,
              time: trigger['time']?.toString() ?? '07:30',
              city: city,
            );
            break;
          }
        }
      }
      if (results[3].data is Map) {
        final rawLogs = (results[3].data as Map)['logs'];
        if (rawLogs is List) {
          logs = rawLogs
              .whereType<Map>()
              .map((e) => ActionAuditItem.fromJson(Map<String, dynamic>.from(e)))
              .toList();
        }
      }
      if (results[4].data is List) {
        memCount = (results[4].data as List).length;
      }
      if (results[5].data is Map) {
        final rawSources = (results[5].data as Map)['sources'];
        if (rawSources is List) {
          knowledge = rawSources
              .whereType<Map>()
              .map((e) => KnowledgeSourceItem.fromJson(Map<String, dynamic>.from(e)))
              .toList();
        }
      }

      if (!mounted) return;
      state = state.copyWith(
        google: google,
        telegram: telegram,
        briefing: briefing,
        auditLogs: logs,
        knowledgeSources: knowledge,
        memoriesCount: memCount,
        isLoading: false,
      );
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(
        isLoading: false,
        error: 'Não foi possível carregar as integrações.',
      );
    }
  }

  Future<String?> requestGoogleConnectUrl() async {
    state = state.copyWith(isBusy: true, error: null, statusMessage: null);
    try {
      final resp = await _dio.get(
        ApiConfig.googleConnectPath,
        queryParameters: {'services': 'calendar,gmail'},
      );
      final url = (resp.data as Map)['authorize_url']?.toString();
      if (!mounted) return url;
      state = state.copyWith(
        isBusy: false,
        googleAuthorizeUrl: url,
        statusMessage: 'Link de autorização Google gerado!',
      );
      return url;
    } on DioException catch (e) {
      final detail = e.response?.data is Map
          ? (e.response!.data as Map)['detail']?.toString()
          : null;
      if (!mounted) return null;
      state = state.copyWith(
        isBusy: false,
        error: detail ?? 'Google OAuth não configurado no servidor.',
      );
      return null;
    }
  }

  Future<void> disconnectGoogle() async {
    state = state.copyWith(isBusy: true, error: null);
    try {
      await _dio.delete(ApiConfig.googleDisconnectPath);
      if (!mounted) return;
      state = state.copyWith(
        isBusy: false,
        statusMessage: 'Google Calendar e Gmail desconectados.',
      );
      await refresh();
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(
        isBusy: false,
        error: 'Erro ao desconectar Google.',
      );
    }
  }

  Future<String?> generateTelegramCode() async {
    state = state.copyWith(isBusy: true, error: null);
    try {
      final resp = await _dio.post(ApiConfig.telegramLinkCodePath);
      final code = (resp.data as Map)['code']?.toString();
      if (!mounted) return code;
      state = state.copyWith(
        isBusy: false,
        telegramLinkCode: code,
        statusMessage: 'Código gerado! Envie /vincular $code para o bot.',
      );
      return code;
    } catch (_) {
      if (!mounted) return null;
      state = state.copyWith(
        isBusy: false,
        error: 'Erro ao gerar código de vínculo do Telegram.',
      );
      return null;
    }
  }

  Future<void> sendTelegramTest() async {
    state = state.copyWith(isBusy: true, error: null);
    try {
      await _dio.post(ApiConfig.telegramTestPath, data: {});
      if (!mounted) return;
      state = state.copyWith(
        isBusy: false,
        statusMessage: 'Notificação de teste enviada no Telegram!',
      );
    } on DioException catch (e) {
      final detail = e.response?.data is Map
          ? (e.response!.data as Map)['detail']?.toString()
          : null;
      if (!mounted) return;
      state = state.copyWith(
        isBusy: false,
        error: detail ?? 'Não foi possível enviar teste no Telegram.',
      );
    }
  }

  Future<void> disconnectTelegram() async {
    state = state.copyWith(isBusy: true, error: null);
    try {
      await _dio.delete(ApiConfig.telegramDisconnectPath);
      if (!mounted) return;
      state = state.copyWith(
        isBusy: false,
        statusMessage: 'Telegram desvinculado.',
      );
      await refresh();
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(
        isBusy: false,
        error: 'Erro ao desvincular Telegram.',
      );
    }
  }

  Future<void> saveMorningBriefing({
    required String time,
    required String city,
    required bool isActive,
  }) async {
    state = state.copyWith(isBusy: true, error: null);
    try {
      await _dio.post(
        ApiConfig.morningBriefingPath,
        data: {
          'time': time.trim(),
          'city': city.trim(),
          'is_active': isActive,
        },
      );
      if (!mounted) return;
      state = state.copyWith(
        isBusy: false,
        briefing: MorningBriefingInfo(
          configured: true,
          isActive: isActive,
          time: time.trim(),
          city: city.trim(),
        ),
        statusMessage: 'Briefing Matinal salvo ($time — $city).',
      );
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(
        isBusy: false,
        error: 'Erro ao salvar configuração do Briefing Matinal.',
      );
    }
  }

  Future<String?> runMorningBriefingNow(String city) async {
    state = state.copyWith(isBusy: true, error: null);
    try {
      final resp = await _dio.post(
        ApiConfig.morningBriefingRunNowPath,
        data: {'city': city.trim(), 'deliver': true},
      );
      final text = (resp.data is Map)
          ? ((resp.data as Map)['briefing']?.toString() ??
              (resp.data as Map)['summary']?.toString() ??
              resp.data.toString())
          : resp.data.toString();
      if (!mounted) return text;
      state = state.copyWith(
        isBusy: false,
        lastBriefingPreview: text,
        statusMessage: 'Briefing gerado e enviado!',
      );
      return text;
    } catch (_) {
      if (!mounted) return null;
      state = state.copyWith(
        isBusy: false,
        error: 'Não foi possível gerar o Briefing agora.',
      );
      return null;
    }
  }

  Future<void> learnUrl({
    required String url,
    String topic = '',
    int maxPages = 3,
  }) async {
    final trimmed = url.trim();
    if (trimmed.isEmpty) return;
    state = state.copyWith(isBusy: true, error: null);
    try {
      final resp = await _dio.post(
        ApiConfig.knowledgeLearnUrlPath,
        data: {
          'url': trimmed,
          if (topic.trim().isNotEmpty) 'topic': topic.trim(),
          'max_pages': maxPages,
        },
        options: Options(receiveTimeout: const Duration(seconds: 60)),
      );
      final chunks = (resp.data is Map) ? (resp.data as Map)['chunks_indexed'] : null;
      if (!mounted) return;
      state = state.copyWith(
        isBusy: false,
        statusMessage: 'Aprendido! ${chunks ?? ""} trechos salvos na Base de Conhecimento.',
      );
      await refresh();
    } on DioException catch (e) {
      final detail = e.response?.data is Map
          ? (e.response!.data as Map)['detail']?.toString()
          : null;
      if (!mounted) return;
      state = state.copyWith(
        isBusy: false,
        error: detail ?? 'Não foi possível ler essa URL.',
      );
    }
  }

  Future<void> deleteKnowledgeSource(String sourceId) async {
    state = state.copyWith(isBusy: true, error: null);
    try {
      await _dio.delete(ApiConfig.knowledgeSourcePath(sourceId));
      if (!mounted) return;
      state = state.copyWith(
        isBusy: false,
        statusMessage: 'Fonte removida da Base de Conhecimento.',
      );
      await refresh();
    } catch (_) {
      if (!mounted) return;
      state = state.copyWith(
        isBusy: false,
        error: 'Erro ao remover fonte de conhecimento.',
      );
    }
  }
}

final integrationsProvider =
    StateNotifierProvider<IntegrationsNotifier, IntegrationsState>((ref) {
  final dio = ref.watch(dioProvider);
  return IntegrationsNotifier(dio);
});
