from unittest.mock import Mock, patch

import paramiko
from django.test import SimpleTestCase

from nmon_monitor.services.paramiko_lab_tool import (
    LAB_HOST,
    LAB_USER,
    ParamikoLabTool,
)


class ParamikoLabToolTests(SimpleTestCase):
    @patch("nmon_monitor.services.paramiko_lab_tool.LAB_PRIVATE_KEY")
    @patch("nmon_monitor.services.paramiko_lab_tool.LAB_KNOWN_HOSTS")
    @patch("nmon_monitor.services.paramiko_lab_tool.paramiko.Ed25519Key.from_private_key_file")
    def test_connection_is_fixed_and_rejects_unknown_hosts(
        self, load_key, known_hosts, private_key
    ):
        known_hosts.is_file.return_value = True
        private_key.is_file.return_value = True
        known_hosts.__str__.return_value = "known_hosts"
        private_key.__str__.return_value = "serversense_lab"
        client = Mock()
        tool = ParamikoLabTool(client_factory=Mock(return_value=client))

        connected = tool._connect()

        self.assertIs(connected, client)
        self.assertEqual(LAB_USER, "root")
        client.load_host_keys.assert_called_once_with("known_hosts")
        self.assertIsInstance(
            client.set_missing_host_key_policy.call_args.args[0],
            paramiko.RejectPolicy,
        )
        client.connect.assert_called_once_with(
            hostname=LAB_HOST,
            username=LAB_USER,
            pkey=load_key.return_value,
            look_for_keys=False,
            allow_agent=False,
            timeout=10,
            banner_timeout=10,
            auth_timeout=10,
        )

    def test_empty_script_is_rejected_before_connecting(self):
        client_factory = Mock()

        with self.assertRaisesRegex(ValueError, "script is required"):
            ParamikoLabTool(client_factory=client_factory).execute_python("  ")

        client_factory.assert_not_called()