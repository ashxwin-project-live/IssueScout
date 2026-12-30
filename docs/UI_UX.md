# UI and motion system

## Libraries.dev components

- `border-beam@1.4.1`: monochrome, low-strength line beam around the search/filter surface. It is decorative and never communicates state by itself.
- `thinking-orbs@0.3.2`: searching/working states while a contribution brief or issue detail loads. A text label remains visible so the animation is not the only status cue.
- `lucide-react`: consistent outline iconography.

Both Libraries.dev packages are MIT-licensed and document React 18+ support. The installed package APIs are documented at [Border Beam](https://libraries.dev/beam) and [Thinking Orbs](https://libraries.dev/orbs).

## Transitions.dev patterns

- Card lift and staggered list entrance: subtle transform/opacity, no layout thrashing.
- Toast entrance: opacity + transform + blur with a short asymmetric easing curve.
- Skeleton shimmer/reveal: skeleton placeholders while data is pending, content reveal when ready.
- Focus ring: visible keyboard focus; never remove outlines without a replacement.
- Reduced motion: all decorative animation is disabled under `prefers-reduced-motion: reduce`.

The implementation uses free/remixable patterns only; no paid-only transition or proprietary Pro asset is included. See [Transitions.dev library](https://transitions.dev/library) and [introduction](https://transitions.dev/detail.html?doc=introduction).

## Interaction principles

- Search filters are reflected in the URL so a search can be shared.
- Search and saved lists expose loading, empty and error states.
- Controls have explicit labels and keyboard focus styles.
- Decorative motion is secondary to readable status text.
- Mobile navigation becomes a dismissible drawer.
