import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../models/assistant_models.dart';
import '../services/api_service.dart';
import '../services/app_localizations.dart';
import '../services/language_service.dart';
import '../services/scan_sync_service.dart';

/// Conversational AI Plant Assistant screen backed by `POST /api/v1/assistant/chat`.
///
/// Works with an optional [scanContext] (from a leaf scan) or in general
/// plant-care mode. Image bytes never leave the device; only text metadata is
/// sent to the backend.
class AssistantScreen extends StatefulWidget {
  const AssistantScreen({
    super.key,
    this.scanContext,
    this.apiService,
  });

  final AssistantContext? scanContext;
  final ApiService? apiService;

  @override
  State<AssistantScreen> createState() => _AssistantScreenState();
}

class _AssistantScreenState extends State<AssistantScreen> {
  final TextEditingController _inputController = TextEditingController();
  final ScrollController _scrollController = ScrollController();

  final List<AssistantMessage> _messages = [];
  List<String> _suggestedQuestions = const [];
  bool _isSending = false;
  String? _errorMessage;
  String? _lastFailedMessage;

  ApiService get _api => widget.apiService ?? ScanSyncService().apiService;

  @override
  void dispose() {
    _inputController.dispose();
    _scrollController.dispose();
    super.dispose();
  }

  List<String> _initialPrompts(AppLocalizations strings) {
    if (widget.scanContext?.hasDetection ?? false) {
      return [
        strings.text('assistant_prompt_treatment'),
        strings.text('assistant_prompt_prevention'),
      ];
    }
    return [
      strings.text('assistant_prompt_general'),
      strings.text('assistant_prompt_prevention'),
    ];
  }

  Future<void> _sendMessage(String rawText) async {
    final text = rawText.trim();
    if (text.isEmpty || _isSending) {
      return;
    }

    final language = context.read<LanguageService>().language;
    final historySnapshot = List<AssistantMessage>.from(_messages);

    setState(() {
      _messages.add(AssistantMessage(role: 'user', content: text));
      _isSending = true;
      _errorMessage = null;
      _lastFailedMessage = null;
      _inputController.clear();
    });
    _scrollToBottom();

    try {
      final reply = await _api.sendAssistantMessage(
        message: text,
        language: language.code,
        context: widget.scanContext,
        conversationHistory: historySnapshot,
      );
      if (!mounted) {
        return;
      }
      setState(() {
        _messages.add(
          AssistantMessage(
            role: 'assistant',
            content: reply.reply,
            provider: reply.provider,
          ),
        );
        _suggestedQuestions = reply.suggestedQuestions;
      });
      _scrollToBottom();
    } on ApiException catch (error) {
      if (!mounted) {
        return;
      }
      setState(() {
        // Remove the unsent user turn so retrying doesn't duplicate it.
        if (_messages.isNotEmpty && _messages.last.isUser) {
          _messages.removeLast();
        }
        _errorMessage = error.message;
        _lastFailedMessage = text;
      });
    } catch (_) {
      if (!mounted) {
        return;
      }
      setState(() {
        if (_messages.isNotEmpty && _messages.last.isUser) {
          _messages.removeLast();
        }
        _errorMessage = AppLocalizations.read(
          context,
        ).text('assistant_offline_hint');
        _lastFailedMessage = text;
      });
    } finally {
      if (mounted) {
        setState(() {
          _isSending = false;
        });
      }
    }
  }

  void _clearChat() {
    setState(() {
      _messages.clear();
      _suggestedQuestions = const [];
      _errorMessage = null;
      _lastFailedMessage = null;
    });
  }

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || !_scrollController.hasClients) {
        return;
      }
      _scrollController.animateTo(
        _scrollController.position.maxScrollExtent,
        duration: const Duration(milliseconds: 220),
        curve: Curves.easeOut,
      );
    });
  }

  @override
  Widget build(BuildContext context) {
    final strings = AppLocalizations.of(context);
    final theme = Theme.of(context);
    final colorScheme = theme.colorScheme;
    final scanContext = widget.scanContext;
    final suggestions = _suggestedQuestions.isNotEmpty
        ? _suggestedQuestions
        : (_messages.isEmpty ? _initialPrompts(strings) : const <String>[]);

    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(strings.text('assistant_title')),
            Text(
              strings.text('assistant_subtitle'),
              style: theme.textTheme.bodySmall?.copyWith(
                color: colorScheme.onSurfaceVariant,
              ),
            ),
          ],
        ),
        actions: [
          if (_messages.isNotEmpty)
            IconButton(
              tooltip: strings.text('assistant_clear'),
              icon: const Icon(Icons.delete_sweep_outlined),
              onPressed: _isSending ? null : _clearChat,
            ),
        ],
      ),
      body: Column(
        children: [
          if (scanContext != null && scanContext.hasDetection)
            _ContextBanner(scanContext: scanContext),
          _DisclaimerBar(text: strings.text('assistant_disclaimer')),
          Expanded(
            child: _messages.isEmpty
                ? _EmptyAssistantView(
                    title: strings.text('assistant_empty_title'),
                    body: strings.text('assistant_empty_body'),
                  )
                : ListView.builder(
                    controller: _scrollController,
                    padding: const EdgeInsets.fromLTRB(16, 12, 16, 12),
                    itemCount: _messages.length + (_isSending ? 1 : 0),
                    itemBuilder: (context, index) {
                      if (index == _messages.length) {
                        return const _TypingBubble();
                      }
                      return _MessageBubble(message: _messages[index]);
                    },
                  ),
          ),
          if (_errorMessage != null)
            _ErrorBanner(
              message: _errorMessage!,
              retryLabel: strings.text('assistant_retry'),
              onRetry: _lastFailedMessage == null
                  ? null
                  : () => _sendMessage(_lastFailedMessage!),
            ),
          if (suggestions.isNotEmpty && !_isSending)
            _SuggestedQuestionsStrip(
              questions: suggestions,
              onSelected: _sendMessage,
            ),
          SafeArea(
            top: false,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 12),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  Expanded(
                    child: TextField(
                      controller: _inputController,
                      enabled: !_isSending,
                      minLines: 1,
                      maxLines: 4,
                      textInputAction: TextInputAction.send,
                      onSubmitted: _sendMessage,
                      decoration: InputDecoration(
                        hintText: strings.text('assistant_input_hint'),
                        border: OutlineInputBorder(
                          borderRadius: BorderRadius.circular(24),
                        ),
                        contentPadding: const EdgeInsets.symmetric(
                          horizontal: 16,
                          vertical: 12,
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  FilledButton(
                    onPressed: _isSending
                        ? null
                        : () => _sendMessage(_inputController.text),
                    style: FilledButton.styleFrom(
                      shape: const CircleBorder(),
                      padding: const EdgeInsets.all(14),
                    ),
                    child: Tooltip(
                      message: strings.text('assistant_send'),
                      child: const Icon(Icons.send_rounded, size: 20),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _ContextBanner extends StatelessWidget {
  const _ContextBanner({required this.scanContext});

  final AssistantContext scanContext;

  @override
  Widget build(BuildContext context) {
    final strings = AppLocalizations.of(context);
    final colorScheme = Theme.of(context).colorScheme;
    final disease = scanContext.disease ??
        (scanContext.topPredictions.isNotEmpty
            ? scanContext.topPredictions.first.disease
            : '');
    final confidencePct = ((scanContext.confidence ?? 0) * 100).toStringAsFixed(
      1,
    );

    return Container(
      width: double.infinity,
      color: colorScheme.primaryContainer.withValues(alpha: 0.45),
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 10),
      child: Row(
        children: [
          Icon(Icons.eco_rounded, size: 18, color: colorScheme.primary),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              strings.text(
                'assistant_context_label',
                values: {'disease': disease, 'confidence': confidencePct},
              ),
              style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                fontWeight: FontWeight.w600,
                color: colorScheme.onPrimaryContainer,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _DisclaimerBar extends StatelessWidget {
  const _DisclaimerBar({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    return Container(
      width: double.infinity,
      color: colorScheme.surfaceContainerHighest.withValues(alpha: 0.6),
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(
            Icons.info_outline_rounded,
            size: 16,
            color: colorScheme.onSurfaceVariant,
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              text,
              style: Theme.of(context).textTheme.bodySmall?.copyWith(
                color: colorScheme.onSurfaceVariant,
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _EmptyAssistantView extends StatelessWidget {
  const _EmptyAssistantView({required this.title, required this.body});

  final String title;
  final String body;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final colorScheme = theme.colorScheme;
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(
              Icons.auto_awesome_rounded,
              size: 48,
              color: colorScheme.primary,
            ),
            const SizedBox(height: 12),
            Text(
              title,
              textAlign: TextAlign.center,
              style: theme.textTheme.titleMedium?.copyWith(
                fontWeight: FontWeight.w700,
              ),
            ),
            const SizedBox(height: 8),
            Text(
              body,
              textAlign: TextAlign.center,
              style: theme.textTheme.bodyMedium?.copyWith(
                color: colorScheme.onSurfaceVariant,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _MessageBubble extends StatelessWidget {
  const _MessageBubble({required this.message});

  final AssistantMessage message;

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final isUser = message.isUser;
    return Align(
      alignment: isUser
          ? AlignmentDirectional.centerEnd
          : AlignmentDirectional.centerStart,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 5),
        padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
        constraints: BoxConstraints(
          maxWidth: MediaQuery.sizeOf(context).width * 0.82,
        ),
        decoration: BoxDecoration(
          color: isUser
              ? colorScheme.primary
              : colorScheme.surfaceContainerHighest,
          borderRadius: BorderRadius.circular(16),
        ),
        child: SelectableText(
          message.content,
          style: Theme.of(context).textTheme.bodyMedium?.copyWith(
            color: isUser ? colorScheme.onPrimary : colorScheme.onSurface,
          ),
        ),
      ),
    );
  }
}

class _TypingBubble extends StatelessWidget {
  const _TypingBubble();

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    return Align(
      alignment: AlignmentDirectional.centerStart,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 5),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
        decoration: BoxDecoration(
          color: colorScheme.surfaceContainerHighest,
          borderRadius: BorderRadius.circular(16),
        ),
        child: const SizedBox.square(
          dimension: 18,
          child: CircularProgressIndicator(strokeWidth: 2),
        ),
      ),
    );
  }
}

class _ErrorBanner extends StatelessWidget {
  const _ErrorBanner({
    required this.message,
    required this.retryLabel,
    this.onRetry,
  });

  final String message;
  final String retryLabel;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    return Container(
      width: double.infinity,
      color: colorScheme.errorContainer,
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
      child: Row(
        children: [
          Icon(
            Icons.error_outline_rounded,
            size: 18,
            color: colorScheme.onErrorContainer,
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              message,
              style: Theme.of(context).textTheme.bodySmall?.copyWith(
                color: colorScheme.onErrorContainer,
              ),
            ),
          ),
          if (onRetry != null)
            TextButton(
              onPressed: onRetry,
              child: Text(retryLabel),
            ),
        ],
      ),
    );
  }
}

class _SuggestedQuestionsStrip extends StatelessWidget {
  const _SuggestedQuestionsStrip({
    required this.questions,
    required this.onSelected,
  });

  final List<String> questions;
  final ValueChanged<String> onSelected;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      height: 44,
      child: ListView.separated(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.symmetric(horizontal: 12),
        itemCount: questions.length,
        separatorBuilder: (_, _) => const SizedBox(width: 8),
        itemBuilder: (context, index) {
          final question = questions[index];
          return ActionChip(
            label: Text(question),
            onPressed: () => onSelected(question),
          );
        },
      ),
    );
  }
}
