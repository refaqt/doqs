# Naming lexicon

Approved vocabulary for **module slugs**, **BOM display names**, and **`[[part]].name`** fields. The validator (`doqs/scripts/validate_names.py`) tokenizes names on spaces and hyphens and warns when a token is not listed here.

Add words via pull request when a new functional term is needed. Prefer existing words over synonyms (e.g. `mount` not `bracket-mount` unless both words are meaningful).

## Motion

- axis
- carriage
- gantry
- slide
- travel

## Drive

- belt
- ballscrew
- leadscrew
- pulley
- coupler
- drive

## Structure

- frame
- plate
- bracket
- mount
- spacer
- shim

## Guidance

- rail
- block
- bearing
- bushing

## Actuation

- motor
- stepper
- servo
- spindle

## Sensing

- switch
- endstop
- probe
- encoder
- limit

## Fastening

- screw
- bolt
- nut
- washer
- insert

## Other

- adapter
- default

## Generic part names in SysML

A bought part that carries requirements gets a generic `abstract part def` named after its job,
never after a brand. Use these names, so every module says the same thing for the same job:

| Job | Generic part | Sub-parts |
| --- | --- | --- |
| Guide the carriage | `LinearGuide` | `GuideRail`, `GuideBlock` |
| Measure the position | `LinearEncoder` | `EncoderScale`, `ReadHead` |
| Drive the carriage | `LinearMotor` | `MotorStator`, `MotorForcer` |

A brand appears only in a realisation, `<Brand><Series><Job>`, for example `HiwinQe15Guide`. See
[From requirements to CAD](requirements-to-cad.md). This table is guidance for SysML names; it is
not part of the token list below.

Machine-readable copy: [data/naming-lexicon.txt](../data/naming-lexicon.txt) (one word per line, used by validators).
