"""Run backend integration tests against a new, temporary PostgreSQL cluster."""

import argparse
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-bin", type=Path, help="Directory containing initdb and pg_ctl")
    args = parser.parse_args()
    backend = Path(__file__).resolve().parents[1]

    def binary(name):
        if args.pg_bin:
            suffix = ".exe" if os.name == "nt" else ""
            return str((args.pg_bin / f"{name}{suffix}").resolve())
        path = shutil.which(name)
        if path is None:
            parser.error(f"{name} was not found. Pass --pg-bin.")
        return path

    initdb, pg_ctl, psql = map(binary, ("initdb", "pg_ctl", "psql"))
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]

    original_directory = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="kaajshongi-test-") as temp:
        cluster = Path(temp) / "cluster"
        log = Path(temp) / "postgres.log"
        # Work outside the repository so application settings cannot load its .env.
        os.chdir(temp)
        try:
            subprocess.run(
                [initdb, "-D", str(cluster), "-U", "kaaj_test", "-A", "trust",
                 "--no-locale", "-E", "UTF8"],
                check=True, capture_output=True, text=True,
            )
            try:
                with (Path(temp) / "pg_ctl.log").open("w") as startup_log:
                    subprocess.run(
                        [pg_ctl, "-D", str(cluster), "-l", str(log),
                         "-o", f"-h 127.0.0.1 -p {port}", "-w", "-t", "20", "start"],
                        check=True, stdout=startup_log, stderr=subprocess.STDOUT,
                    )
                client = [psql, "-X", "-h", "127.0.0.1", "-p", str(port), "-U", "kaaj_test",
                          "-d", "postgres", "-v", "ON_ERROR_STOP=1"]
                data_directory = subprocess.run(
                    [*client, "-Atc", "SHOW data_directory"],
                    check=True, capture_output=True, text=True,
                ).stdout.strip()
                if Path(data_directory).resolve() != cluster.resolve():
                    raise RuntimeError("Refusing to migrate a database outside the temporary cluster")
                for migration in sorted((backend.parent / "database" / "migrations").glob("*.sql")):
                    subprocess.run([*client, "-q", "-f", str(migration)], check=True)
                os.environ.update(
                    DATABASE_URL=f"postgresql+asyncpg://kaaj_test@127.0.0.1:{port}/postgres",
                    SUPABASE_URL="https://storage.example.test",
                    SUPABASE_SECRET_KEY="unused-integration-test-key",
                    JWT_SECRET_KEY="disposable-integration-test-signing-key",
                    JWT_ALGORITHM="HS256",
                    KAAJ_DISPOSABLE_TEST_CLUSTER="1",
                )
                sys.path.insert(0, str(backend))
                suite = unittest.defaultTestLoader.discover(str(backend / "tests"), "test_*.py")
                result = unittest.TextTestRunner(verbosity=2).run(suite)
                return 0 if result.wasSuccessful() else 1
            finally:
                if (cluster / "postmaster.pid").exists():
                    subprocess.run(
                        [pg_ctl, "-D", str(cluster), "-m", "fast", "-w", "stop"], check=True
                    )
        except subprocess.CalledProcessError as error:
            print(error.stderr or error.stdout or str(error), file=sys.stderr)
            for process_log in (Path(temp) / "pg_ctl.log", log):
                if process_log.exists():
                    print(process_log.read_text(errors="replace"), file=sys.stderr)
            return 1
        finally:
            os.chdir(original_directory)


if __name__ == "__main__":
    sys.exit(main())
