import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:kouboo/features/prototype/pages/prototype_scene_page.dart';
import 'package:kouboo/features/prototype/prototype_fixtures.dart';
import 'package:kouboo/features/prototype/prototype_state.dart';

void main() {
  testWidgets(
      'renders one scene card per speech segment without a manual add button',
      (tester) async {
    final state = demoPrototypeState();
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          prototypeStoreProvider.overrideWith(
            (ref) => PrototypeStore(initialState: state),
          ),
        ],
        child: const MaterialApp(home: PrototypeScenePage()),
      ),
    );

    expect(find.byKey(const Key('speech-segment-card')), findsNWidgets(2));
    expect(find.text('添加画面段落'), findsNothing);
    expect(find.text('添加全屏素材'), findsNWidgets(2));
    expect(find.text('添加画中画'), findsNothing);
  });
}
