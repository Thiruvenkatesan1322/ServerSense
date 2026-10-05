from concurrent.futures import ThreadPoolExecutor, wait
from threading import Event
import uuid

from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from nmon_monitor.services.cpu_ticket_queue_service import (
    POLL_INTERVAL_SECONDS,
    claim_next_cpu_ticket,
    investigate_claimed_cpu_ticket,
    poller_heartbeat,
    release_poller,
)


class Command(BaseCommand):
    help = "Poll local demo CPU tickets every five seconds; investigate only, never auto-approve."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Perform one poll and finish any claimed investigation.")

    def handle(self, *args, **options):
        token = uuid.uuid4().hex
        if not poller_heartbeat(token):
            raise CommandError("A CPU ticket worker is already running")
        self.stdout.write("CPU ticket polling active: every 5 seconds; one investigation at a time; approval required for remediation.")
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="cpu-ticket")
        future = None
        idle = Event()
        try:
            while True:
                if not poller_heartbeat(token):
                    raise CommandError("CPU ticket worker lease was replaced")
                if future is not None and future.done():
                    future.result()
                    future = None
                if future is None:
                    ticket = claim_next_cpu_ticket(token)
                    if ticket is not None:
                        self.stdout.write(f"{ticket.number}: investigation started")
                        future = executor.submit(investigate_claimed_cpu_ticket, ticket.ticket_id, token)
                if options["once"]:
                    break
                close_old_connections()
                idle.wait(POLL_INTERVAL_SECONDS)
        except KeyboardInterrupt:
            self.stdout.write("Stopping intake; finishing the current read-only investigation.")
        finally:
            try:
                while future is not None and not future.done():
                    if not poller_heartbeat(token):
                        break
                    wait([future], timeout=POLL_INTERVAL_SECONDS)
                if future is not None:
                    future.result()
            finally:
                executor.shutdown(wait=True)
                release_poller(token)
                close_old_connections()
        self.stdout.write("CPU ticket polling stopped.")