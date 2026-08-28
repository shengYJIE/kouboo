import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'app.dart';
import 'core/auth/session_store.dart';
import 'features/prototype/prototype_fixtures.dart';

List<Override> productionOverrides(SessionStore sessionStore) => [
      sessionStoreProvider.overrideWithValue(sessionStore),
      backendIntegrationEnabledProvider.overrideWithValue(true),
      prototypePreviewModeProvider.overrideWithValue(false),
    ];

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final prefs = await SharedPreferences.getInstance();
  final sessionStore = SessionStore(prefs: prefs);
  runApp(
    ProviderScope(
      overrides: productionOverrides(sessionStore),
      child: const KoubooApp(),
    ),
  );
}
