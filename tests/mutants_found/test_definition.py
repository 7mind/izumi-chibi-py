"""Tests that mutants of the definition layer asked for (see tools/mutate)."""

from izumi.distage import BindingKind, DIKey, ModuleDef


class Plugin:
    pass


def test_a_set_named_after_a_freeze_is_declared_under_its_name() -> None:
    module = ModuleDef()
    plugins = module.many(Plugin)
    unnamed = module.freeze()
    assert [binding.key for binding in unnamed.bindings] == [DIKey.of(set[Plugin])]

    plugins.named("extra").add_value(Plugin())

    named = DIKey.of(set[Plugin], "extra")
    assert [(binding.kind, binding.key) for binding in module.freeze().bindings] == [
        (BindingKind.SET, named),
        (BindingKind.ELEMENT, named),
    ]
