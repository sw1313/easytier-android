"""Start isolated loopback peers and fail before emulator tests if either exits."""

import argparse
from pathlib import Path
import socket
import subprocess
import time


def start_peers(peer, repository):
    repository = repository.resolve()
    directory = repository / '.ci-peer'
    directory.mkdir(exist_ok=True)
    peers = [('peer', 'exit', 21150, 21151), ('manual', 'manual', 21110, 21111)]
    started = []
    try:
        for name, config, port, rpc in peers:
            work = directory / name
            work.mkdir(exist_ok=True)
            with (directory / f'{name}.log').open('wb') as log:
                process = subprocess.Popen([
                    str(peer.resolve()), '-c', str(repository / f'.github/scripts/emulator-{config}.toml'),
                    '--rpc-portal', f'127.0.0.1:{rpc}',
                ], cwd=work, stdout=log, stderr=log)
            started.append(process)
            (directory / f'{name}.pid').write_text(str(process.pid))
            deadline = time.monotonic() + 20
            while True:
                if process.poll() is not None:
                    raise RuntimeError(f'{name} reference peer exited with {process.returncode}; see .ci-peer/{name}.log')
                try:
                    with socket.create_connection(('127.0.0.1', port), timeout=0.5):
                        break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise RuntimeError(f'{name} reference peer did not listen on {port}')
                    time.sleep(0.1)
        # In particular, catch RPC bind failures after the transport opened.
        time.sleep(0.5)
        if any(process.poll() is not None for process in started):
            raise RuntimeError('A reference peer exited during startup; see .ci-peer/*.log')
        print('Both reference peers are ready, with separate RPC ports and state directories.')
        return started
    except Exception:
        for process in started:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=5)
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('peer', type=Path)
    arguments = parser.parse_args()
    start_peers(arguments.peer, Path.cwd())
