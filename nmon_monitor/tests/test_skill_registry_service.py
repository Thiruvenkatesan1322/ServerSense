import os
import tempfile

from django.test import SimpleTestCase

from nmon_monitor.services.skill_registry_service import (
    REGISTERED_EXECUTORS,
    REGISTERED_TOOLS,
    Skill,
    SkillDefinitionError,
    SkillMatch,
    SkillRegistry,
    get_skill_registry,
    load_skill,
)


_SYNTHETIC_SKILL = """---
schema_version: 1
skill_id: temp_skill
routing:
  metrics: [cpu]
  priority: 10
actions:
  - id: enabled_action
    kind: remediate
    executor: terminate_high_cpu_lab_task
    requires: [ssh]
    risk: HIGH
  - id: missing_tool_action
    kind: remediate
    executor: terminate_high_cpu_lab_task
    requires: [winrm]
    risk: HIGH
  - id: unregistered_executor_action
    kind: remediate
    executor: rm_rf_everything
    requires: [ssh]
    risk: HIGH
  - id: no_executor_action
    kind: remediate
    executor: null
    risk: MEDIUM
  - id: investigate_action
    kind: investigate
    risk: NONE
---
# Body
Guidance only.
"""


class SkillRegistryTests(SimpleTestCase):
    def _write(self, directory: str, name: str, content: str) -> str:
        path = os.path.join(directory, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)
        return path

    def test_real_cpu_skill_loads_and_derives_execution(self):
        registry = get_skill_registry()
        skill = registry.get("cpu_troubleshooting")
        self.assertIsNotNone(skill)
        enabled = {action.id for action in skill.executable_actions()}
        self.assertEqual(enabled, {"cpu_pause_process", "cpu_kill_process"})

    def test_execution_enabled_is_derived_not_trusted(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self._write(directory, "temp_skill.md", _SYNTHETIC_SKILL)
            skill = load_skill(path)
        by_id = {action.id: action for action in skill.actions}
        # Registered executor + available tool -> executable.
        self.assertTrue(by_id["enabled_action"].execution_enabled)
        # Registered executor but a required tool that is not wired -> gated off.
        self.assertFalse(by_id["missing_tool_action"].execution_enabled)
        # Unknown executor -> never executable even if tools are present.
        self.assertFalse(by_id["unregistered_executor_action"].execution_enabled)
        # No executor bound -> recommendation only.
        self.assertFalse(by_id["no_executor_action"].execution_enabled)
        # Investigation actions never execute.
        self.assertFalse(by_id["investigate_action"].execution_enabled)

    def test_registered_gates_match_governed_executors(self):
        self.assertIn("temporarily_pause_high_cpu_lab_task", REGISTERED_EXECUTORS)
        self.assertIn("terminate_high_cpu_lab_task", REGISTERED_EXECUTORS)
        self.assertIn("ssh", REGISTERED_TOOLS)
        self.assertNotIn("winrm", REGISTERED_TOOLS)

    def test_routing_selects_cpu_skill_for_cpu_signals(self):
        registry = get_skill_registry()
        matches = registry.route(metric="cpu", text="server has high cpu")
        self.assertTrue(matches)
        self.assertEqual(matches[0].skill.skill_id, "cpu_troubleshooting")
        self.assertIn("metric:cpu", matches[0].matched_signals)

    def test_routing_returns_nothing_for_unrelated_signal(self):
        registry = get_skill_registry()
        self.assertEqual(registry.route(metric="gpu"), [])

    def test_missing_frontmatter_raises(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self._write(directory, "bad.md", "# no frontmatter\n")
            with self.assertRaises(SkillDefinitionError):
                load_skill(path)

    def test_registry_from_directory_ignores_non_markdown(self):
        with tempfile.TemporaryDirectory() as directory:
            self._write(directory, "cpu_troubleshooting.md", _SYNTHETIC_SKILL)
            self._write(directory, "notes.txt", "ignore me")
            registry = SkillRegistry.from_directory(directory)
        self.assertEqual({skill.skill_id for skill in registry.all()}, {"temp_skill"})

    def _match(self, skill_id: str, score: int, priority: int = 0) -> SkillMatch:
        skill = Skill(
            skill_id=skill_id, version="1", category="x", title=skill_id,
            routing={"priority": priority}, supported_os=(), policy_id="",
            required_tools=(), depends_on=(), actions=(), validation=(), body="", path="",
        )
        return SkillMatch(skill, score, ())

    def test_select_returns_primary_and_supporting(self):
        registry = SkillRegistry({})
        selection = registry.select([self._match("a", 5), self._match("b", 2)])
        self.assertEqual(selection.primary.skill_id, "a")
        self.assertEqual([s.skill_id for s in selection.supporting], ["b"])
        self.assertFalse(selection.ambiguous)

    def test_select_consults_tie_breaker_only_when_ambiguous(self):
        registry = SkillRegistry({})
        called = {}

        def tie_breaker(candidates):
            called["used"] = True
            return list(reversed(candidates))

        selection = registry.select(
            [self._match("a", 5), self._match("b", 5)], tie_breaker=tie_breaker
        )
        self.assertTrue(selection.ambiguous)
        self.assertTrue(called.get("used"))
        self.assertEqual(selection.primary.skill_id, "b")

    def test_select_ignores_tie_breaker_when_winner_is_clear(self):
        registry = SkillRegistry({})

        def tie_breaker(candidates):
            raise AssertionError("tie breaker must not run for a clear winner")

        selection = registry.select(
            [self._match("a", 9), self._match("b", 1)], tie_breaker=tie_breaker
        )
        self.assertEqual(selection.primary.skill_id, "a")
        self.assertFalse(selection.ambiguous)

    def test_route_evidence_corroboration_adds_signal(self):
        registry = get_skill_registry()
        matches = registry.route(metric="cpu", evidence_metrics=["cpu"])
        self.assertIn("evidence:cpu", matches[0].matched_signals)

    def test_all_four_metric_skills_load_with_one_executable_action(self):
        registry = get_skill_registry()
        expected = {
            "cpu_troubleshooting": {"cpu_pause_process", "cpu_kill_process"},
            "memory_troubleshooting": {"memory_terminate_process"},
            "disk_troubleshooting": {"disk_clean_cache"},
            "network_troubleshooting": {"network_pause_process"},
        }
        for skill_id, executable_ids in expected.items():
            skill = registry.get(skill_id)
            self.assertIsNotNone(skill, skill_id)
            self.assertEqual(
                {action.id for action in skill.executable_actions()}, executable_ids
            )

    def test_each_metric_routes_to_its_own_skill(self):
        registry = get_skill_registry()
        for metric, skill_id in (
            ("cpu", "cpu_troubleshooting"),
            ("memory", "memory_troubleshooting"),
            ("disk", "disk_troubleshooting"),
            ("network", "network_troubleshooting"),
        ):
            matches = registry.route(metric=metric)
            self.assertTrue(matches, metric)
            self.assertEqual(matches[0].skill.skill_id, skill_id)

    def test_depends_on_pulls_dependencies_into_supporting(self):
        registry = get_skill_registry()
        matches = registry.route(metric="cpu")
        selection = registry.select(matches)
        self.assertEqual(selection.primary.skill_id, "cpu_troubleshooting")
        supporting_ids = {skill.skill_id for skill in selection.supporting}
        # cpu_troubleshooting declares depends_on: [disk, memory]
        self.assertIn("disk_troubleshooting", supporting_ids)
        self.assertIn("memory_troubleshooting", supporting_ids)

    def test_registered_executors_cover_all_metrics(self):
        for executor in (
            "terminate_high_memory_lab_task",
            "clean_old_user_cache_files",
            "temporarily_pause_network_lab_task",
        ):
            self.assertIn(executor, REGISTERED_EXECUTORS)

    def test_skill_packages_load_optional_assets(self):
        registry = get_skill_registry()
        for skill_id in (
            "cpu_troubleshooting",
            "memory_troubleshooting",
            "disk_troubleshooting",
            "network_troubleshooting",
        ):
            skill = registry.get(skill_id)
            self.assertIsNotNone(skill, skill_id)
            self.assertIn("investigation", skill.prompts)
            self.assertIn("planning", skill.prompts)
            self.assertTrue(skill.examples, skill_id)
            self.assertEqual(skill.workflow.get("policy_id"), skill.policy_id)
            self.assertTrue((skill.tools or {}).get("executors"), skill_id)
