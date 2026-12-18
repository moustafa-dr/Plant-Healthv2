import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../services/api_service.dart';
import '../services/app_localizations.dart';
import '../services/language_service.dart';
import '../services/scan_sync_service.dart';
import '../services/theme_service.dart';
import '../utils/dashboard_palette.dart';
import 'about_screen.dart';
import 'browse_diseases_screen.dart';

/// The dashboard's Settings tab.
///
/// Holds the preferences that used to live as header icons (language, theme)
/// plus the secondary destinations that no longer have their own tab
/// (the disease library and About).
class SettingsScreen extends StatelessWidget {
  const SettingsScreen({super.key, this.onOpenLibrary});

  /// Invoked for the "Disease Library" row. When null the screen pushes
  /// [BrowseDiseasesScreen] itself, so the tab works standalone.
  final VoidCallback? onOpenLibrary;

  @override
  Widget build(BuildContext context) {
    final strings = AppLocalizations.of(context);
    final palette = context.dashboard;
    final languageService = context.watch<LanguageService>();
    final themeService = context.watch<ThemeService>();

    return ColoredBox(
      color: palette.backdropBottom,
      child: SafeArea(
        bottom: false,
        child: ListView(
          padding: EdgeInsets.fromLTRB(
            20,
            16,
            20,
            MediaQuery.paddingOf(context).bottom + 102,
          ),
          children: [
            Text(
              strings.text('settings'),
              style: Theme.of(context).textTheme.headlineMedium?.copyWith(
                fontWeight: FontWeight.w800,
                color: palette.ink,
                letterSpacing: -0.6,
              ),
            ),
            const SizedBox(height: 20),
            _SettingsCard(
              title: strings.text('settings_language'),
              children: [
                for (final language in AppLanguage.values)
                  RadioListTile<AppLanguage>(
                    value: language,
                    // ignore: deprecated_member_use
                    groupValue: languageService.language,
                    // ignore: deprecated_member_use
                    onChanged: (selected) {
                      if (selected != null) {
                        languageService.setLanguage(selected);
                      }
                    },
                    contentPadding: EdgeInsets.zero,
                    dense: true,
                    title: Text(
                      language.label,
                      style: TextStyle(color: palette.ink),
                    ),
                  ),
              ],
            ),
            const SizedBox(height: 14),
            _SettingsCard(
              title: strings.text('settings_appearance'),
              children: [
                SwitchListTile.adaptive(
                  contentPadding: EdgeInsets.zero,
                  value: themeService.isDarkMode,
                  onChanged: (_) => themeService.toggleTheme(),
                  title: Text(
                    strings.text(
                      themeService.isDarkMode ? 'dark_mode' : 'light_mode',
                    ),
                    style: TextStyle(color: palette.ink),
                  ),
                  secondary: Icon(
                    themeService.isDarkMode
                        ? Icons.dark_mode_rounded
                        : Icons.light_mode_rounded,
                    color: palette.primary,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 14),
            const _BackendSyncCard(),
            _SettingsCard(
              title: strings.text('settings_library'),
              children: [
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(
                    Icons.menu_book_rounded,
                    color: palette.primary,
                  ),
                  title: Text(
                    strings.text('settings_library'),
                    style: TextStyle(color: palette.ink),
                  ),
                  subtitle: Text(
                    strings.text('settings_library_hint'),
                    style: TextStyle(color: palette.inkSoft, fontSize: 12),
                  ),
                  trailing: const Icon(Icons.chevron_right_rounded),
                  onTap: () {
                    final openLibrary = onOpenLibrary;
                    if (openLibrary != null) {
                      openLibrary();
                      return;
                    }
                    Navigator.of(context).push(
                      MaterialPageRoute<void>(
                        builder: (_) => const BrowseDiseasesScreen(),
                      ),
                    );
                  },
                ),
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(
                    Icons.info_outline_rounded,
                    color: palette.primary,
                  ),
                  title: Text(
                    strings.text('about'),
                    style: TextStyle(color: palette.ink),
                  ),
                  trailing: const Icon(Icons.chevron_right_rounded),
                  onTap: () => Navigator.of(context).push(
                    MaterialPageRoute<void>(
                      builder: (_) => const AboutScreen(),
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 20),
            Center(
              child: Text(
                '${strings.text('settings_version')} 1.0.0',
                style: TextStyle(color: palette.inkSoft, fontSize: 12),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// Backend connection status + scan-history sync controls.
///
/// Network calls are only made on user action (sync / check server) or by the
/// app-level background sync; building the Settings tab never blocks on I/O.
class _BackendSyncCard extends StatefulWidget {
  const _BackendSyncCard();

  @override
  State<_BackendSyncCard> createState() => _BackendSyncCardState();
}

class _BackendSyncCardState extends State<_BackendSyncCard> {
  final ScanSyncService _sync = ScanSyncService();

  @override
  void initState() {
    super.initState();
    _initialize();
  }

  Future<void> _initialize() async {
    await _sync.loadSavedBaseUrl();
    await _sync.refreshPendingCount();
  }

  Future<void> _checkServer() async {
    await Future.wait([
      _sync.refreshPendingCount(),
      _sync.checkBackendHealth(),
    ]);
  }

  Future<void> _editServerUrl() async {
    final strings = AppLocalizations.read(context);
    final controller = TextEditingController(text: _sync.baseUrl);
    final input = await showDialog<String>(
      context: context,
      builder: (dialogContext) {
        String? errorText;
        return StatefulBuilder(
          builder: (context, setDialogState) {
            return AlertDialog(
              title: Text(strings.text('backend_server_url')),
              content: TextField(
                controller: controller,
                autofocus: true,
                keyboardType: TextInputType.url,
                autocorrect: false,
                decoration: InputDecoration(
                  hintText: strings.text('backend_server_url_hint'),
                  errorText: errorText,
                ),
              ),
              actions: [
                TextButton(
                  onPressed: () => Navigator.of(dialogContext).pop(),
                  child: Text(strings.text('cancel')),
                ),
                FilledButton(
                  onPressed: () {
                    final candidate = tryNormalizeBackendBaseUrl(
                      controller.text,
                    );
                    if (candidate == null) {
                      setDialogState(() {
                        errorText = strings.text('backend_server_url_invalid');
                      });
                      return;
                    }
                    Navigator.of(dialogContext).pop(candidate);
                  },
                  child: Text(strings.text('save')),
                ),
              ],
            );
          },
        );
      },
    );
    controller.dispose();
    if (input == null || !mounted) {
      return;
    }
    final saved = await _sync.setBaseUrl(input);
    if (!mounted) {
      return;
    }
    if (!saved) {
      return;
    }
    await _checkServer();
  }

  Future<void> _syncNow() async {
    final outcome = await _sync.syncPending();
    if (outcome.isSuccess) {
      await _sync.checkBackendHealth();
    }
    if (!mounted) {
      return;
    }
    final strings = AppLocalizations.read(context);
    final String message;
    if (outcome.isSuccess) {
      message = outcome.syncedCount > 0
          ? strings.text(
              'sync_done',
              values: {'count': '${outcome.syncedCount}'},
            )
          : strings.text('sync_nothing');
    } else if (outcome.errorCode == 'NETWORK_ERROR' ||
        outcome.errorCode == 'TIMEOUT') {
      message = strings.text('backend_no_connection');
    } else {
      message = strings.text(
        'sync_failed',
        values: {'error': outcome.errorMessage ?? outcome.errorCode ?? ''},
      );
    }
    ScaffoldMessenger.of(
      context,
    ).showSnackBar(SnackBar(content: Text(message)));
  }

  static String _formatTime(DateTime value) {
    final local = value.toLocal();
    String two(int number) => number.toString().padLeft(2, '0');
    return '${local.year}-${two(local.month)}-${two(local.day)} '
        '${two(local.hour)}:${two(local.minute)}';
  }

  @override
  Widget build(BuildContext context) {
    final strings = AppLocalizations.of(context);
    final palette = context.dashboard;

    return AnimatedBuilder(
      animation: _sync,
      builder: (context, _) {
        final health = _sync.backendHealth;
        final checking = _sync.isCheckingHealth;
        final IconData statusIcon;
        final Color statusColor;
        final String statusText;
        if (checking) {
          statusIcon = Icons.cloud_sync_rounded;
          statusColor = palette.primary;
          statusText = strings.text('backend_status_checking');
        } else if (health != null) {
          if (health.isOk) {
            statusIcon = Icons.cloud_done_rounded;
            statusColor = palette.primary;
            statusText = strings.text('backend_status_online');
          } else {
            statusIcon = Icons.cloud_sync_rounded;
            statusColor = Colors.orange.shade700;
            statusText = strings.text('backend_status_degraded');
          }
        } else if (_sync.healthErrorCode != null) {
          statusIcon = Icons.cloud_off_rounded;
          statusColor = Theme.of(context).colorScheme.error;
          statusText = strings.text('backend_status_offline');
        } else {
          statusIcon = Icons.cloud_queue_rounded;
          statusColor = palette.inkSoft;
          statusText = strings.text('backend_status_unchecked');
        }

        final pending = _sync.pendingCount;
        final lastSynced = _sync.lastSyncedAt;
        final pendingText = pending == null
            ? strings.text('backend_pending_scans', values: {'count': '0'})
            : pending == 0
            ? strings.text('backend_all_synced')
            : strings.text(
                pending == 1 ? 'backend_pending_one' : 'backend_pending_scans',
                values: {'count': '$pending'},
              );

        return _SettingsCard(
          title: strings.text('settings_backend'),
          children: [
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: checking
                  ? const SizedBox(
                      width: 24,
                      height: 24,
                      child: Center(
                        child: SizedBox(
                          width: 18,
                          height: 18,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        ),
                      ),
                    )
                  : Icon(statusIcon, color: statusColor),
              title: Tooltip(
                message: strings.text('backend_server_url'),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Flexible(
                      child: Text(
                        statusText,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          color: palette.ink,
                          fontSize: 14,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                    const SizedBox(width: 4),
                    Icon(
                      Icons.edit_rounded,
                      size: 14,
                      color: palette.inkSoft,
                    ),
                  ],
                ),
              ),
              subtitle: Text(
                strings.text(
                  'backend_status_url',
                  values: {'url': _sync.baseUrl},
                ),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(color: palette.inkSoft, fontSize: 11.5),
              ),
              onTap: _editServerUrl,
              trailing: IconButton(
                tooltip: strings.text('backend_check_server'),
                onPressed: checking ? null : _checkServer,
                icon: Icon(Icons.refresh_rounded, color: palette.primary),
              ),
            ),
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: Icon(
                pending == 0
                    ? Icons.cloud_done_rounded
                    : Icons.cloud_upload_rounded,
                color: palette.primary,
              ),
              title: Text(
                pendingText,
                style: TextStyle(color: palette.ink, fontSize: 14),
              ),
              subtitle: Text(
                lastSynced == null
                    ? strings.text('backend_never_synced')
                    : strings.text(
                        'backend_last_synced',
                        values: {'time': _formatTime(lastSynced)},
                      ),
                style: TextStyle(color: palette.inkSoft, fontSize: 12),
              ),
            ),
            Padding(
              padding: const EdgeInsets.only(top: 4, bottom: 10),
              child: SizedBox(
                width: double.infinity,
                child: FilledButton.icon(
                  onPressed: _sync.isSyncing ? null : _syncNow,
                  icon: _sync.isSyncing
                      ? const SizedBox(
                          width: 16,
                          height: 16,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      : const Icon(Icons.sync_rounded, size: 18),
                  label: Text(
                    strings.text(_sync.isSyncing ? 'syncing' : 'sync_now'),
                  ),
                ),
              ),
            ),
          ],
        );
      },
    );
  }
}

class _SettingsCard extends StatelessWidget {
  const _SettingsCard({required this.title, required this.children});

  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final palette = context.dashboard;
    // Material, not a decorated Container: ListTile paints its background and
    // ink splash onto the nearest Material ancestor, so a plain coloured box in
    // between hides them and trips a framework assertion.
    return Material(
      color: palette.card,
      clipBehavior: Clip.antiAlias,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(20),
        side: BorderSide(color: palette.cardBorder),
      ),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 14, 16, 8),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              title,
              style: TextStyle(
                color: palette.inkSoft,
                fontSize: 12,
                fontWeight: FontWeight.w700,
                letterSpacing: 0.4,
              ),
            ),
            const SizedBox(height: 6),
            ...children,
          ],
        ),
      ),
    );
  }
}
