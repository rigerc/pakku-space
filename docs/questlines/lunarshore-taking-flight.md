# LunarShore: Taking Flight

Chapter `taking_flight` in the Ember's Questing book `main`, for Create Aeronautics and its Simulated and Offroad modules. Written on 2026-12-24 with Questy 0.1.0.

## Brief

**Confirmed by the user:** one chapter of about 30 quests, from ground vehicle to hot-air balloon, propeller craft and levitite. Sensors and docking are side quests. Rewards match the existing chapters.

**Assumed:**

- The player has andesite casing. The first quest has no dependency on the Create chapter, like the other chapters.
- Quests with an advancement task use the advancement's title, as the Create chapter does.
- Hidden advancements, creative items and command rewards are left out.
- No reward skips a stage: brass only comes after the first quest that needs brass, and no quest gives End stone powder before the player has made some.

**Unresolved:** the other thruster mods (Propulsion, Gadgets & Gizmos, Flight Control, AeroEngine) are left for a later chapter.

## Main path

| Quest | Title | Task | Rewards | After |
|---|---|---|---|---|
| physics_assembler | Applied Kinematics | advancement `simulated:applied_kinematics` | 200 XP, 1 super_glue, 16 andesite_alloy | - |
| steering_wheel | Unpowered Steering | advancement `simulated:unpowered_steering` | 250 XP, 16 shaft, 2 comparator | physics_assembler |
| portable_engine | Steamless Engine | advancement `simulated:steamless_engine` | 400 XP, 8 coal_block, 32 iron_ingot | steering_wheel |
| wheels | Rolling Start | 4 × `offroad:wheel_mount`; 4 × `offroad:tire` | 500 XP, 8 dried_kelp_block, 8 andesite_casing | portable_engine |
| envelope | Hold Your Breath | 64 × `#aeronautics:envelope` | 400 XP, 32 white_wool, 32 stick | wheels |
| burner | Full of Hot Air | 1 × `aeronautics:adjustable_burner` | 400 XP, 4 coal_block, 4 lever | envelope |
| balloon | Head in the Clouds | advancement `aeronautics:head_in_the_clouds` | 700 XP, 64 white_wool, 1 super_glue | burner |
| propeller | For Every Action... | advancement `aeronautics:for_every_action` | 500 XP, 4 propeller, 16 cogwheel | balloon |
| propeller_bearing | In Thrust We Trust | advancement `aeronautics:in_thrust_we_trust` | 800 XP, 16 white_sail, 16 brass_ingot | propeller |
| gyroscopic_mechanism | Convoluted Circumvolutions | advancement `simulated:convoluted_circumvolutions` | 800 XP, 32 brass_nugget, 16 iron_sheet | propeller_bearing |
| gyroscopic_bearing | Steady Hands | 1 × `aeronautics:gyroscopic_propeller_bearing` | 900 XP, 32 white_sail, 4 brass_casing | gyroscopic_mechanism |
| end_stone_powder | Moon Dust | 16 × `aeronautics:end_stone_powder` | 1000 XP, 8 zinc_ingot, 4 blaze_cake | gyroscopic_bearing |
| levitite | Unidentified Floating Object | advancement `aeronautics:unidentified_floating_object` | 3000 XP, 64 end_stone_powder, 16 brass_casing, 8 diamond_block | end_stone_powder |

## Side quests

| Quest | Title | Task | Rewards | After |
|---|---|---|---|---|
| handle | Get a Grip! | advancement `simulated:get_a_grip` | 200 XP, 32 iron_nugget, 16 bread | physics_assembler |
| rope | Learning the Ropes | advancement `simulated:learning_the_ropes` | 300 XP, 32 string, 8 industrial_iron_block | physics_assembler |
| plunger_launcher | Stuck Together | advancement `simulated:stuck_together` | 800 XP, 16 slime_ball, 32 copper_ingot | rope |
| diagram | Measure Once, Build Twice | advancement `simulated:measure_once_build_twice` | 250 XP, 16 paper, 8 andesite_alloy | physics_assembler |
| swivel_bearing | You Spin Me Right Round | advancement `simulated:you_spin_me_right_round` | 400 XP, 16 cogwheel, 8 industrial_iron_block | steering_wheel |
| honey_glue | Not Gonna Sugarcoat It | advancement `simulated:not_gonna_sugarcoat_it` | 400 XP, 8 honey_bottle, 8 iron_sheet | wheels |
| borehead | Boring Work | 1 × `offroad:borehead_bearing`; 2 × `offroad:rockcutting_wheel` | 900 XP, 2 item_vault, 64 torch | wheels |
| altitude_sensor | No Pressure | advancement `simulated:no_pressure` | 400 XP, 32 redstone, 4 comparator | balloon |
| steam_vent | Letting Off Steam | 1 × `aeronautics:steam_vent` | 700 XP, 8 fluid_tank, 8 copper_block | balloon |
| cloud_disc | Song of the Sky | advancement `aeronautics:song_of_the_sky` | 600 XP, 1 jukebox, 4 phantom_membrane | balloon |
| aviators_goggles | High Fashion | advancement `aeronautics:high_fashion` | 400 XP, 16 leather, 8 golden_carrot | propeller |
| velocity_sensor | Speed is Key | advancement `simulated:speed_is_key` | 500 XP, 32 redstone, 4 electron_tube | propeller_bearing |
| mounted_cannon | Heavier Artillery | advancement `aeronautics:heavier_artillery` | 700 XP, 64 potato, 32 baked_potato | propeller_bearing |
| ghostbuster | Ghostbuster | advancement `aeronautics:ghostbuster` | 1000 XP, 2 golden_apple, 8 phantom_membrane | mounted_cannon |
| gimbal_sensor | The Definition of "Up" | advancement `simulated:the_definition_of_up` | 700 XP, 2 compass, 8 electron_tube | gyroscopic_mechanism |
| navigation_table | Thataway! | advancement `simulated:thataway` | 900 XP, 2 compass, 4 redstone_link | gyroscopic_mechanism |
| docking_connector | A Calculated Connection | advancement `simulated:a_calculated_connection` | 1000 XP, 8 fluid_tank, 4 item_vault | gyroscopic_bearing |
| linked_typewriter | Fly by Wire | 1 × `simulated:linked_typewriter` | 1000 XP, 8 redstone_link, 8 electron_tube | gyroscopic_bearing |

## Checks

- Questy's dry run and `eq_validate`: no problems, 127 quests loaded in the book.
- Recipes, IDs and advancements come from the running server and the mod's jar. Descriptions follow the mod's own in-game tutorials.
- **Not tested in game:** layout, claiming, rewards and whether each advancement fires as described.
