import 'dart:async';
import 'dart:io';

import 'package:app_settings/app_settings.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:just_audio/just_audio.dart';
import 'package:path/path.dart' as path;
import 'package:path_provider/path_provider.dart';
import 'package:record/record.dart';

import '../../../core/theme/kouboo_theme.dart';
import '../../assets/asset_service.dart';
import '../prototype_fixtures.dart';
import '../prototype_state.dart';
import '../widgets/prototype_components.dart';

/// 录音能力抽象：生产实现包装 record 插件的 AudioRecorder，测试注入假实现。
abstract class VoiceRecorder {
  Future<bool> hasPermission();
  Future<void> start(String path);
  Future<void> pause();
  Future<void> resume();
  Future<String?> stop();
  Future<void> cancel();
  Future<void> dispose();
}

typedef VoiceRecorderFactory = VoiceRecorder Function();
typedef VoiceFilePreview = Future<void> Function(String path);
typedef OpenVoiceAppSettings = Future<void> Function();

class _PluginVoiceRecorder implements VoiceRecorder {
  _PluginVoiceRecorder() : _recorder = AudioRecorder();

  final AudioRecorder _recorder;

  @override
  Future<bool> hasPermission() => _recorder.hasPermission();

  @override
  Future<void> start(String path) {
    return _recorder.start(
      const RecordConfig(encoder: AudioEncoder.aacLc),
      path: path,
    );
  }

  @override
  Future<void> pause() => _recorder.pause();

  @override
  Future<void> resume() => _recorder.resume();

  @override
  Future<String?> stop() => _recorder.stop();

  @override
  Future<void> cancel() => _recorder.cancel();

  @override
  Future<void> dispose() => _recorder.dispose();
}

class PrototypeVoiceRecordPage extends ConsumerStatefulWidget {
  const PrototypeVoiceRecordPage({
    super.key,
    this.recorderFactory,
    this.appDirectoryBuilder,
    this.previewFile,
    this.openAppSettings,
  });

  final VoiceRecorderFactory? recorderFactory;
  final Future<Directory> Function()? appDirectoryBuilder;
  final VoiceFilePreview? previewFile;
  final OpenVoiceAppSettings? openAppSettings;

  static const minSeconds = 10;
  static const maxSeconds = 30;
  static const defaultScript = approvedVoiceSampleText;

  @override
  ConsumerState<PrototypeVoiceRecordPage> createState() =>
      _PrototypeVoiceRecordPageState();
}

class _PrototypeVoiceRecordPageState
    extends ConsumerState<PrototypeVoiceRecordPage>
    with WidgetsBindingObserver {
  late final VoiceRecorder _recorder =
      widget.recorderFactory?.call() ?? _PluginVoiceRecorder();
  Timer? _timer;
  var _elapsed = 0;
  var _recording = false;
  var _paused = false;
  var _submitting = false;
  File? _file;
  String? _error;
  var _canRetryUpload = false;
  var _permissionDenied = false;
  AudioPlayer? _previewPlayer;

  bool get _canSubmit =>
      !_submitting &&
      _file != null &&
      _elapsed >= PrototypeVoiceRecordPage.minSeconds;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _timer?.cancel();
    _recorder.dispose();
    _previewPlayer?.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (_recording && !_paused && state != AppLifecycleState.resumed) {
      unawaited(_pause());
    }
  }

  @override
  Widget build(BuildContext context) {
    return KoubooPageScaffold(
      title: '录制声音样本',
      bottomAction: BottomActionButton(
        label: _submitting ? '提交中…' : '使用这段声音',
        onPressed: _canSubmit ? () => _submit() : null,
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text('可选朗读提示', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 8),
          const DecoratedBox(
            decoration: BoxDecoration(
              color: Color(0x1AFFFFFF),
              borderRadius: BorderRadius.all(Radius.circular(12)),
            ),
            child: Padding(
              padding: EdgeInsets.all(16),
              child: Text(PrototypeVoiceRecordPage.defaultScript),
            ),
          ),
          const SizedBox(height: 20),
          Center(
            child: Text(
              '$_elapsed 秒 / ${PrototypeVoiceRecordPage.maxSeconds} 秒',
              style: Theme.of(context).textTheme.headlineSmall,
            ),
          ),
          const SizedBox(height: 8),
          MockWaveform(playing: _recording && !_paused),
          const SizedBox(height: 12),
          Center(
            child: Text(
              _recording
                  ? (_paused ? '已暂停' : '录音中，最长 30 秒')
                  : _file == null
                      ? '至少录制 ${PrototypeVoiceRecordPage.minSeconds} 秒才能提交'
                      : _elapsed >= PrototypeVoiceRecordPage.minSeconds
                          ? '录音完成，可以提交'
                          : '时长不足 ${PrototypeVoiceRecordPage.minSeconds} 秒',
              style: const TextStyle(color: Colors.white70),
            ),
          ),
          const SizedBox(height: 20),
          Wrap(
            alignment: WrapAlignment.center,
            spacing: 12,
            runSpacing: 12,
            children: [
              if (!_recording && _file == null)
                FilledButton.tonalIcon(
                  onPressed: _submitting ? null : _start,
                  icon: const Icon(Icons.mic),
                  label: const Text('开始录音'),
                )
              else ...[
                if (_recording) ...[
                  FilledButton.tonalIcon(
                    onPressed: _paused ? _resume : _pause,
                    icon: Icon(_paused ? Icons.play_arrow : Icons.pause),
                    label: Text(_paused ? '继续' : '暂停'),
                  ),
                  FilledButton.tonalIcon(
                    onPressed: _stop,
                    icon: const Icon(Icons.stop),
                    label: const Text('完成录制'),
                  ),
                  if (_paused)
                    OutlinedButton.icon(
                      onPressed: _stopAndPreview,
                      icon: const Icon(Icons.headphones),
                      label: const Text('结束并试听'),
                    ),
                ],
              ],
              if (_file != null && !_recording)
                OutlinedButton.icon(
                  onPressed: _submitting ? null : _previewRecording,
                  icon: const Icon(Icons.play_arrow),
                  label: const Text('试听录音'),
                ),
              if (_file != null)
                OutlinedButton.icon(
                  onPressed: _submitting ? null : _reRecord,
                  icon: const Icon(Icons.refresh),
                  label: const Text('重新录制'),
                ),
            ],
          ),
          if (_error != null) ...[
            const SizedBox(height: 16),
            Text(
              _error!,
              textAlign: TextAlign.center,
              style: const TextStyle(color: KoubooColors.error),
            ),
            if (_canRetryUpload)
              Center(
                child: TextButton(
                  onPressed: _submitting ? null : _submit,
                  child: const Text('重新上传'),
                ),
              ),
            if (_permissionDenied)
              Center(
                child: TextButton(
                  onPressed: _openSystemSettings,
                  child: const Text('打开系统设置'),
                ),
              ),
          ],
        ],
      ),
    );
  }

  Future<Directory> _appDirectory() {
    final builder = widget.appDirectoryBuilder;
    if (builder != null) return builder();
    return getApplicationDocumentsDirectory();
  }

  Future<void> _start() async {
    setState(() => _error = null);
    if (!await _recorder.hasPermission()) {
      setState(() {
        _error = '未获得麦克风权限，请在系统设置中允许后重试';
        _permissionDenied = true;
      });
      return;
    }
    final directory = await _appDirectory();
    final file = File(
      path.join(
        directory.path,
        'voice-${DateTime.now().millisecondsSinceEpoch}.m4a',
      ),
    );
    await _recorder.start(file.path);
    if (!mounted) return;
    setState(() {
      _file = file;
      _elapsed = 0;
      _recording = true;
      _paused = false;
      _canRetryUpload = false;
      _permissionDenied = false;
    });
    _timer?.cancel();
    _timer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (!mounted || _paused) return;
      setState(() => _elapsed += 1);
      if (_elapsed >= PrototypeVoiceRecordPage.maxSeconds) {
        _stop();
      }
    });
  }

  Future<void> _pause() async {
    await _recorder.pause();
    if (mounted) setState(() => _paused = true);
  }

  Future<void> _resume() async {
    await _recorder.resume();
    if (mounted) setState(() => _paused = false);
  }

  Future<void> _stop() async {
    _timer?.cancel();
    final stoppedPath = await _recorder.stop();
    final candidate =
        stoppedPath?.trim().isNotEmpty == true ? File(stoppedPath!) : _file;
    final valid = candidate != null &&
        candidate.existsSync() &&
        candidate.lengthSync() > 0;
    if (mounted) {
      setState(() {
        _recording = false;
        _paused = false;
        _file = valid ? candidate : null;
        if (!valid) _error = '录音文件不存在或为空，请重新录制';
      });
    }
  }

  Future<void> _stopAndPreview() async {
    await _stop();
    await _previewRecording();
  }

  Future<void> _previewRecording() async {
    final file = _file;
    if (file == null) return;
    try {
      final previewFile = widget.previewFile;
      if (previewFile != null) {
        await previewFile(file.path);
      } else {
        final player = _previewPlayer ??= AudioPlayer();
        await player.stop();
        await player.setFilePath(file.path);
        await player.play();
      }
    } on PlayerException {
      if (mounted) setState(() => _error = '录音试听失败，请重试');
    }
  }

  Future<void> _openSystemSettings() {
    return widget.openAppSettings?.call() ?? AppSettings.openAppSettings();
  }

  Future<void> _reRecord() async {
    _timer?.cancel();
    await _recorder.cancel();
    final file = _file;
    if (file != null && file.existsSync()) {
      await file.delete();
    }
    if (mounted) {
      setState(() {
        _file = null;
        _elapsed = 0;
        _recording = false;
        _paused = false;
        _error = null;
        _canRetryUpload = false;
        _permissionDenied = false;
      });
    }
  }

  Future<void> _submit() async {
    if (_recording) await _stop();
    final file = _file;
    if (file == null || !_canSubmit) return;
    setState(() {
      _submitting = true;
      _error = null;
      _canRetryUpload = false;
    });
    try {
      await ref
          .read(prototypeStoreProvider.notifier)
          .submitVoiceRecording(file);
      if (file.existsSync()) file.deleteSync();
      if (mounted) Navigator.of(context).pop();
    } on AssetServiceException catch (error) {
      if (!mounted) return;
      setState(() {
        _error = error.message;
        _canRetryUpload = error.uploadId != null;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() => _error = '提交失败，请检查网络后重试');
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }
}
