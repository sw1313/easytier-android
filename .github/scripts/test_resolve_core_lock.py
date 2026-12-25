import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch
import tempfile
import zipfile


spec = importlib.util.spec_from_file_location('resolve_core_lock', Path(__file__).with_name('resolve-core-lock.py'))
resolver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(resolver)


class DependencyConflictTests(unittest.TestCase):
    def test_new_upstream_requirement_unlocks_old_transitive_pin(self):
        message = '''error: failed to select a version for `resolv-conf`.
... required by hickory-resolver (locked to 0.25.2)
versions that meet the requirements ^0.7.0 (locked to 0.7.3) are: 0.7.3
previously selected package `resolv-conf v0.7.6`
which satisfies dependency resolv-conf = ^0.7.6 of package easytier'''
        self.assertEqual(resolver.conflicting_locked_spec(
            message, {('resolv-conf', '0.7.3'), ('hickory-resolver', '0.25.2')}, []), 'resolv-conf@0.7.3')

    def test_existing_selected_pin_remains_supported(self):
        message = 'error: failed to select a version for `socket2`.\npreviously selected package `socket2 v0.5.7`'
        self.assertEqual(resolver.conflicting_locked_spec(message, {('socket2', '0.5.7')}, []), 'socket2@0.5.7')

    def test_only_explicitly_named_locked_version_is_unlocked(self):
        message = 'error: failed to select a version for `resolv-conf`.\n(locked to 0.7.3)\npreviously selected package `resolv-conf v0.7.6`'
        self.assertEqual(resolver.conflicting_locked_spec(
            message, {('resolv-conf', '0.7.3'), ('resolv-conf', '0.8.0')}, []), 'resolv-conf@0.7.3')

    def test_repeated_target_does_not_loop(self):
        message = 'error: failed to select a version for `resolv-conf`.\n(locked to 0.7.3)\npreviously selected package `resolv-conf v0.7.6`'
        self.assertIsNone(resolver.conflicting_locked_spec(message, {('resolv-conf', '0.7.3')}, ['resolv-conf@0.7.3']))

    def test_unlocked_or_unrelated_packages_are_not_updated(self):
        message = 'error: failed to select a version for `resolv-conf`.\npreviously selected package `resolv-conf v0.7.6`'
        self.assertIsNone(resolver.conflicting_locked_spec(message, {('other', '0.7.6')}, []))

    def test_non_resolution_errors_fail_closed(self):
        self.assertIsNone(resolver.conflicting_locked_spec('error: failed to download dependency', {('resolv-conf', '0.7.3')}, []))

    def restore_archive(self, members):
        def download(arguments, **_):
            directory = Path(arguments[arguments.index('--dir') + 1])
            filename = arguments[arguments.index('--pattern') + 1]
            with zipfile.ZipFile(directory / filename, 'w') as archive:
                for name, content in members.items():
                    archive.writestr('easytier-android-2.7.2-md4/' + name, content)
        with tempfile.TemporaryDirectory() as directory, patch.object(resolver.subprocess, 'run', side_effect=download):
            workspace = Path(directory)
            resolver.restore_published_lock(workspace, 'stable', '2.7.2-md4')
            return (workspace / 'Cargo.lock').read_bytes()

    def test_modern_stable_archive_uses_channel_lock_not_bundled_lock(self):
        self.assertEqual(self.restore_archive({'stable/Cargo.lock': b'modern', 'Cargo.lock': b'bundled'}), b'modern')

    def test_older_stable_archives_remain_restorable(self):
        self.assertEqual(self.restore_archive({'Cargo.lock': b'legacy-tested-lock'}), b'legacy-tested-lock')


if __name__ == '__main__':
    unittest.main()
