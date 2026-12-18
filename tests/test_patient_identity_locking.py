import threading

import pytest
from sqlalchemy import text

from backend.database.connection import engine
from backend.database.patient_identity_repository import (
    acquire_identity_mapping_lock,
)


def _acquire_lock(connection, shared):
    acquire_identity_mapping_lock(
        connection=connection,
        shared=shared,
    )


def test_multiple_shared_locks_can_coexist():
    """
    Two independent transactions should acquire shared locks
    simultaneously.
    """

    with engine.connect() as connection_a:
        with connection_a.begin():
            _acquire_lock(connection_a, shared=True)

            with engine.connect() as connection_b:
                with connection_b.begin():
                    _acquire_lock(connection_b, shared=True)

                    result = connection_b.execute(
                        text("SELECT 1")
                    ).scalar_one()

                    assert result == 1


def test_exclusive_lock_waits_for_shared_lock_release():
    """
    An exclusive lock must not be available while another
    transaction holds the shared lock.
    """

    with engine.connect() as shared_connection:
        with shared_connection.begin():
            _acquire_lock(shared_connection, shared=True)

            with engine.connect() as exclusive_connection:
                with exclusive_connection.begin():
                    exclusive_result = exclusive_connection.execute(
                        text("""
                            SELECT pg_try_advisory_xact_lock(
                                731942,
                                1
                            )
                        """)
                    ).scalar_one()

                    assert exclusive_result is False

        # The shared transaction has now ended and released its lock.

        with engine.connect() as exclusive_connection:
            with exclusive_connection.begin():
                exclusive_result = exclusive_connection.execute(
                    text("""
                        SELECT pg_try_advisory_xact_lock(
                            731942,
                            1
                        )
                    """)
                ).scalar_one()

                assert exclusive_result is True


def test_exclusive_lock_blocks_new_shared_locks():
    """
    A transaction holding the exclusive lock must prevent
    another transaction from acquiring a shared lock.
    """

    with engine.connect() as exclusive_connection:
        with exclusive_connection.begin():
            _acquire_lock(exclusive_connection, shared=False)

            with engine.connect() as shared_connection:
                with shared_connection.begin():
                    shared_result = shared_connection.execute(
                        text("""
                            SELECT pg_try_advisory_xact_lock_shared(
                                731942,
                                1
                            )
                        """)
                    ).scalar_one()

                    assert shared_result is False

        # The exclusive transaction has ended.

        with engine.connect() as shared_connection:
            with shared_connection.begin():
                shared_result = shared_connection.execute(
                    text("""
                        SELECT pg_try_advisory_xact_lock_shared(
                            731942,
                            1
                        )
                    """)
                ).scalar_one()

                assert shared_result is True