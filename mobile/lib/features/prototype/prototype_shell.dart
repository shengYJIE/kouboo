import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'pages/prototype_home_page.dart';
import 'pages/prototype_extract_page.dart';
import 'pages/prototype_library_pages.dart';
import 'pages/prototype_voice_page.dart';
import 'prototype_fixtures.dart';

class PrototypeShell extends ConsumerStatefulWidget {
  const PrototypeShell({super.key, this.remoteMode = false});

  final bool remoteMode;

  @override
  ConsumerState<PrototypeShell> createState() => _PrototypeShellState();
}

class _PrototypeShellState extends ConsumerState<PrototypeShell> {
  @override
  void initState() {
    super.initState();
    if (widget.remoteMode) {
      Future.microtask(
        ref.read(prototypeStoreProvider.notifier).loadRemoteLibraries,
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final selectedTab = ref.watch(
      prototypeStoreProvider.select((value) => value.selectedTab),
    );
    final pages = [
      PrototypeHomePage(
        onStart: () => _openExtract(context),
        onOpenVoice: () => _openVoice(context),
      ),
      const PrototypeProjectsPage(),
      const PrototypeResourcesPage(),
      const PrototypeProfilePage(),
    ];

    return Scaffold(
      body: IndexedStack(index: selectedTab, children: pages),
      bottomNavigationBar: NavigationBar(
        selectedIndex: selectedTab,
        onDestinationSelected: (value) {
          final store = ref.read(prototypeStoreProvider.notifier);
          store.selectTab(value);
          if (value == 1 || value == 2) {
            unawaited(store.loadRemoteLibraries());
          }
        },
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.home_outlined),
            selectedIcon: Icon(Icons.home),
            label: '首页',
          ),
          NavigationDestination(
            icon: Icon(Icons.video_library_outlined),
            selectedIcon: Icon(Icons.video_library),
            label: '项目',
          ),
          NavigationDestination(
            icon: Icon(Icons.folder_outlined),
            selectedIcon: Icon(Icons.folder),
            label: '资源',
          ),
          NavigationDestination(
            icon: Icon(Icons.person_outline),
            selectedIcon: Icon(Icons.person),
            label: '我的',
          ),
        ],
      ),
    );
  }

  void _openExtract(BuildContext context) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (context) => const PrototypeExtractPage(),
      ),
    );
  }

  void _openVoice(BuildContext context) {
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        builder: (context) => const PrototypeVoicePage(),
      ),
    );
  }
}
