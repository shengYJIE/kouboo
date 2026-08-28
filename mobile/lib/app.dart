import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'core/theme/kouboo_theme.dart';
import 'features/auth/auth_page.dart';
import 'features/auth/auth_provider.dart';
import 'features/prototype/prototype_shell.dart';

final backendIntegrationEnabledProvider = Provider<bool>((_) => false);

class KoubooApp extends ConsumerWidget {
  const KoubooApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return MaterialApp(
      title: 'Kouboo',
      debugShowCheckedModeBanner: false,
      theme: koubooDarkTheme(),
      home: ref.watch(backendIntegrationEnabledProvider)
          ? const _AuthGate()
          : const PrototypeShell(),
    );
  }
}

class _AuthGate extends ConsumerStatefulWidget {
  const _AuthGate();

  @override
  ConsumerState<_AuthGate> createState() => _AuthGateState();
}

class _AuthGateState extends ConsumerState<_AuthGate> {
  @override
  void initState() {
    super.initState();
    Future.microtask(
      () => ref.read(authControllerProvider.notifier).checkSession(),
    );
  }

  @override
  Widget build(BuildContext context) {
    return switch (ref.watch(authControllerProvider).status) {
      AuthStatus.initial => const Scaffold(
          body: Center(child: CircularProgressIndicator()),
        ),
      AuthStatus.authenticated => const PrototypeShell(remoteMode: true),
      AuthStatus.unauthenticated => const AuthPage(),
    };
  }
}
