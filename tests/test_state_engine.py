import pytest
from schemas import EncounterState, Combatant, DamageEvent, EntityType, DamageType
from state_engine import CombatStateEngine


@pytest.fixture
def base_encounter():
    return EncounterState(
        encounter_id="enc_01",
        round=1,
        active_turn_index=0,
        combatants=[
            Combatant(
                id="c1",
                name="Player Hero",
                type=EntityType.PLAYER,
                armor_class=16,
                max_hp=40,
                current_hp=40,
            ),
            Combatant(
                id="c2",
                name="Iron Silk Guard",
                type=EntityType.ENEMY,
                armor_class=13,
                max_hp=20,
                current_hp=20,
                tactical_tags=["Aggressive"],
                faction="Iron Silk",
            ),
        ],
    )


def test_apply_damage_within_bounds(base_encounter):
    event = DamageEvent(
        target_id="c2",
        damage_entries=[{"amount": 8, "damage_type": DamageType.SLASHING}],
    )
    result = CombatStateEngine.apply_damage_event(base_encounter, event)

    assert result["current_hp"] == 12
    assert result["is_down"] is False
    assert base_encounter.combatants[1].current_hp == 12


def test_apply_damage_sums_multiple_damage_types(base_encounter):
    event = DamageEvent(
        target_id="c2",
        damage_entries=[
            {"amount": 6, "damage_type": DamageType.PIERCING},
            {"amount": 5, "damage_type": DamageType.COLD},
        ],
    )
    result = CombatStateEngine.apply_damage_event(base_encounter, event)

    assert result["damage_taken"] == 11
    assert result["current_hp"] == 9
    assert base_encounter.combatants[1].current_hp == 9


def test_damage_clamping_to_zero_and_incapacitation(base_encounter):
    event = DamageEvent(
        target_id="c2",
        damage_entries=[{"amount": 50, "damage_type": DamageType.FIRE}],  # Overkill
    )
    result = CombatStateEngine.apply_damage_event(base_encounter, event)

    assert result["current_hp"] == 0
    assert result["is_down"] is True
    assert "Incapacitated" in base_encounter.combatants[1].conditions


def test_healing_restores_hp(base_encounter):
    base_encounter.combatants[1].current_hp = 10

    event = DamageEvent(target_id="c2", healing_amount=5)
    result = CombatStateEngine.apply_damage_event(base_encounter, event)

    assert result["current_hp"] == 15
    assert result["healing_received"] == 5
    assert base_encounter.combatants[1].current_hp == 15


def test_healing_clamps_to_max_hp(base_encounter):
    base_encounter.combatants[1].current_hp = 18

    event = DamageEvent(target_id="c2", healing_amount=10)
    result = CombatStateEngine.apply_damage_event(base_encounter, event)

    assert result["current_hp"] == 20
    assert base_encounter.combatants[1].current_hp == 20


def test_healing_clears_incapacitated_condition(base_encounter):
    base_encounter.combatants[1].current_hp = 0
    base_encounter.combatants[1].conditions.append("Incapacitated")

    event = DamageEvent(target_id="c2", healing_amount=5)
    result = CombatStateEngine.apply_damage_event(base_encounter, event)

    assert result["current_hp"] == 5
    assert "Incapacitated" not in base_encounter.combatants[1].conditions


def test_damage_and_healing_combine_in_one_event(base_encounter):
    event = DamageEvent(
        target_id="c2",
        damage_entries=[{"amount": 8, "damage_type": DamageType.FIRE}],
        healing_amount=3,
    )
    result = CombatStateEngine.apply_damage_event(base_encounter, event)

    # Net change is 8 damage - 3 healing = 5.
    assert result["current_hp"] == 15
    assert base_encounter.combatants[1].current_hp == 15


def test_apply_condition_add(base_encounter):
    event = DamageEvent(
        target_id="c2",
        condition_name="Stunned",
        condition_action="add",
    )
    result = CombatStateEngine.apply_damage_event(base_encounter, event)

    assert "Stunned" in result["conditions"]
    assert "Stunned" in base_encounter.combatants[1].conditions


def test_apply_condition_remove(base_encounter):
    base_encounter.combatants[1].conditions.append("Stunned")

    event = DamageEvent(
        target_id="c2",
        condition_name="Stunned",
        condition_action="remove",
    )
    result = CombatStateEngine.apply_damage_event(base_encounter, event)

    assert "Stunned" not in result["conditions"]
    assert "Stunned" not in base_encounter.combatants[1].conditions


def test_update_equipment_sets_weapon(base_encounter):
    result = CombatStateEngine.update_equipment(base_encounter, "c1", "Rapier")

    assert result["combatant_id"] == "c1"
    assert result["weapon_equipped"] == "Rapier"
    assert base_encounter.combatants[0].weapon_equipped == "Rapier"


def test_update_equipment_unknown_combatant_raises(base_encounter):
    with pytest.raises(ValueError):
        CombatStateEngine.update_equipment(base_encounter, "does_not_exist", "Rapier")


def test_advance_turn_cycle(base_encounter):
    assert base_encounter.round == 1
    assert base_encounter.active_turn_index == 0

    CombatStateEngine.advance_turn(base_encounter)
    assert base_encounter.round == 1
    assert base_encounter.active_turn_index == 1

    CombatStateEngine.advance_turn(base_encounter)
    assert base_encounter.round == 2
    assert base_encounter.active_turn_index == 0

def _combatant(cid, type_, conditions=()):
    return Combatant(
        id=cid, name=cid, type=type_, armor_class=10, max_hp=10,
        current_hp=0 if "Incapacitated" in conditions else 10, conditions=list(conditions),
    )


def test_advance_turn_skips_incapacitated_enemies():
    enc = EncounterState(
        encounter_id="e",
        combatants=[
            _combatant("hero", EntityType.PLAYER),
            _combatant("down1", EntityType.ENEMY, ["Incapacitated"]),
            _combatant("down2", EntityType.ENEMY, ["Incapacitated"]),
            _combatant("orc", EntityType.ENEMY),
        ],
    )
    CombatStateEngine.advance_turn(enc)
    assert (enc.active_turn_index, enc.round) == (3, 1)


def test_advance_turn_skip_across_the_round_boundary():
    enc = EncounterState(
        encounter_id="e",
        active_turn_index=1,
        combatants=[
            _combatant("down", EntityType.ENEMY, ["Incapacitated"]),
            _combatant("hero", EntityType.PLAYER),
            _combatant("down2", EntityType.ENEMY, ["Incapacitated"]),
        ],
    )
    CombatStateEngine.advance_turn(enc)
    # Wraps past both downed enemies: the hero again, next round.
    assert (enc.active_turn_index, enc.round) == (1, 2)


def test_advance_turn_never_skips_incapacitated_players_or_npcs():
    enc = EncounterState(
        encounter_id="e",
        combatants=[
            _combatant("orc", EntityType.ENEMY),
            _combatant("hero", EntityType.PLAYER, ["Incapacitated"]),
            _combatant("guide", EntityType.NPC, ["Incapacitated"]),
        ],
    )
    CombatStateEngine.advance_turn(enc)
    assert enc.active_turn_index == 1
    CombatStateEngine.advance_turn(enc)
    assert enc.active_turn_index == 2


def test_advance_turn_does_not_skip_other_conditions():
    enc = EncounterState(
        encounter_id="e",
        combatants=[
            _combatant("orc", EntityType.ENEMY),
            _combatant("stunned", EntityType.ENEMY, ["Stunned", "Unconscious"]),
        ],
    )
    CombatStateEngine.advance_turn(enc)
    assert enc.active_turn_index == 1


def test_advance_turn_with_every_combatant_skipped_changes_nothing():
    enc = EncounterState(
        encounter_id="e",
        round=3,
        active_turn_index=1,
        combatants=[
            _combatant("down1", EntityType.ENEMY, ["Incapacitated"]),
            _combatant("down2", EntityType.ENEMY, ["Incapacitated"]),
        ],
    )
    CombatStateEngine.advance_turn(enc)
    assert (enc.active_turn_index, enc.round) == (1, 3)
