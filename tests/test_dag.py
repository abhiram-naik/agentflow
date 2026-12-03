import pytest
from conftest import diamond, node, spec

from agentflow.dag import DagError, Graph, find_cycle, stages, topological_order, validate
from agentflow.models import WorkflowSpec
from agentflow.templates import list_templates


def errors_of(s: WorkflowSpec) -> list[str]:
    with pytest.raises(DagError) as exc:
        validate(s)
    return exc.value.errors


def test_diamond_is_valid_and_ordered():
    graph = validate(diamond())
    order = topological_order(graph)
    assert order == ["in", "a", "b", "c", "out"]
    assert stages(graph) == [["in"], ["a", "b"], ["c"], ["out"]]


def test_stages_use_longest_path():
    # in -> a -> b -> out, plus a shortcut in -> b: b must still come after a.
    s = spec(
        [node("in", "input"), node("a"), node("b"), node("out", "output")],
        [("in", "a"), ("a", "b"), ("in", "b"), ("b", "out")],
    )
    assert stages(validate(s)) == [["in"], ["a"], ["b"], ["out"]]


def test_cycle_is_reported_with_its_path():
    s = spec(
        [node("in", "input"), node("a", label="A"), node("b", label="B"), node("c", label="C"), node("out", "output")],
        [("in", "a"), ("a", "b"), ("b", "c"), ("c", "a"), ("c", "out")],
    )
    errs = errors_of(s)
    assert any(e.startswith("cycle detected: A -> B -> C -> A") for e in errs)


def test_find_cycle_none_for_dag():
    assert find_cycle(Graph.from_spec(diamond())) is None


def test_topological_order_raises_on_cycle():
    s = spec([node("a"), node("b")], [("a", "b"), ("b", "a")])
    with pytest.raises(DagError):
        topological_order(Graph.from_spec(s))


def test_needs_exactly_one_input_and_an_output():
    s = spec([node("in1", "input"), node("in2", "input"), node("a")], [("in1", "a"), ("in2", "a")])
    errs = errors_of(s)
    assert any("exactly one Input node (found 2)" in e for e in errs)
    assert any("at least one Output node" in e for e in errs)


def test_input_and_output_direction_rules():
    s = spec(
        [node("in", "input"), node("a"), node("out", "output")],
        [("in", "a"), ("a", "out"), ("out", "in")],
    )
    errs = errors_of(s)
    assert any("Input node" in e and "incoming" in e for e in errs)
    assert any("Output node" in e and "outgoing" in e for e in errs)


def test_disconnected_agent_and_bad_edges():
    s = spec(
        [node("in", "input"), node("a"), node("lonely", label="Lonely"), node("out", "output")],
        [("in", "a"), ("a", "out"), ("a", "a"), ("a", "ghost"), ("in", "a")],
    )
    errs = errors_of(s)
    assert any('"Lonely" has no input' in e for e in errs)
    assert any("connected to itself" in e for e in errs)
    assert any("does not exist" in e for e in errs)
    assert any("duplicate edge" in e for e in errs)


def test_unreachable_island_is_reported():
    # x -> y is an island: x has no input, and y is fed only by x, so neither can ever run.
    s = spec(
        [node("in", "input"), node("a"), node("x", label="X"), node("y", label="Y"), node("out", "output")],
        [("in", "a"), ("a", "out"), ("x", "y")],
    )
    errs = errors_of(s)
    assert any('"X" has no input' in e for e in errs)
    assert any(e == 'not reachable from the Input node: "Y"' for e in errs)


def test_cycle_inside_an_island_is_reported():
    s = spec(
        [node("in", "input"), node("a"), node("x"), node("y"), node("out", "output")],
        [("in", "a"), ("a", "out"), ("x", "y"), ("y", "x")],
    )
    assert any("cycle detected" in e for e in errors_of(s))


def test_duplicate_ids_and_node_limit():
    s = spec([node("in", "input"), node("a"), node("a"), node("out", "output")], [("in", "a"), ("a", "out")])
    assert any("duplicate node ids: a" in e for e in errors_of(s))
    many = spec([node(f"n{i}") for i in range(5)], [])
    with pytest.raises(DagError) as exc:
        validate(many, max_nodes=3)
    assert any("the limit is 3" in e for e in exc.value.errors)


def test_long_chain_does_not_hit_recursion_limit():
    n = 3000
    nodes = [node("in", "input")] + [node(f"n{i}") for i in range(n)] + [node("out", "output")]
    edges = [("in", "n0")] + [(f"n{i}", f"n{i + 1}") for i in range(n - 1)] + [(f"n{n - 1}", "out")]
    graph = validate(spec(nodes, edges), max_nodes=n + 2)
    assert len(stages(graph)) == n + 2


def test_descendants():
    graph = Graph.from_spec(diamond())
    assert set(graph.descendants("a")) == {"c", "out"}
    assert graph.descendants("out") == []


@pytest.mark.parametrize("template", list_templates(), ids=lambda t: t["id"])
def test_every_template_is_valid(template):
    validate(WorkflowSpec.model_validate(template["spec"]))
