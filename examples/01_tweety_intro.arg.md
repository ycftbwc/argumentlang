# Philosophy & Flight: Strict vs. Defeasible Reasoning

- **Type:** Entity
- **Entities (Entity):** socrates, polly, tweety

## 1. Strict Deduction From Axioms

- **Human(x: Entity):** {x} is human.
- **Mortal(x: Entity):** {x} is mortal.
- **Premise `Human(socrates)`** *(axiom, source: Definitional premise)*

### Rule: HumansAreMortal(x: Entity) [strict]
- **If:** Human(x)
- **Then:** Mortal(x)
- **Summary:** Every human is mortal.

### Argument: SocratesMortal -> Mortal(socrates)
- **By:** HumansAreMortal(socrates) from Human(socrates)

## 2. Defeasible Default, Rebuttal, and Preference

- **Bird(x: Entity):** {x} is a bird.
- **ClippedWings(x: Entity):** {x} has clipped wings.
- **SoakedFeathers(x: Entity):** {x} has soaked feathers right now.
- **CanFly(x: Entity):** {x} can fly.
  - **Not:** {x} cannot fly.

- **Premise `Bird(polly)`** *(empirical, 98%, source: Aviary intake registry #14)*
- **Premise `ClippedWings(polly)`** *(empirical, 95%, source: Veterinary check 2026-11-10)*

### Rule: BirdsFly(x: Entity) [defeasible]
- **If:** Bird(x)
- **Then:** CanFly(x)
- **Summary:** Birds typically can fly.

### Rule: ClippedCannotFly(x: Entity) [defeasible]
- **If:** ClippedWings(x)
- **Then:** !CanFly(x)
- **Summary:** Birds with clipped wings typically cannot fly.

### Argument: PollyFlies -> CanFly(polly)
- **By:** BirdsFly(polly) from Bird(polly)

### Rebuttal: PollyCannotFly -> !CanFly(polly) (against PollyFlies)
- **By:** ClippedCannotFly(polly) from ClippedWings(polly)

- **Prefer** PollyCannotFly over PollyFlies: Specific veterinary condition overrides generic avian default.

## 3. Undercutter vs. Rebuttal

Tweety's soaked feathers disable the normal `BirdsFly` inference without proving `!CanFly(tweety)`.

- **Premise `Bird(tweety)`** *(empirical, 90%, source: Field observation log #7)*
- **Premise `SoakedFeathers(tweety)`** *(empirical, 85%, source: Storm sensor & visual confirmation)*

### Argument: TweetyFlies -> CanFly(tweety)
- **By:** BirdsFly(tweety) from Bird(tweety)

### Undercutter: TweetyWetUndercut (against TweetyFlies)
- SoakedFeathers(tweety)
