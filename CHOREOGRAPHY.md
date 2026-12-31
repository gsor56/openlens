# OpenLens `/story/` choreography

This route presents OpenLens as a small, inspectable workspace through one original, scroll-controlled 3D film. Keep the existing `/` route unchanged during review. Use the existing static HTML/CSS/JavaScript stack and the existing shared navigation and footer behavior. The video is illustrative atmosphere, never evidence of live product behavior.

## Direction

**The OpenLens instrument:** a clean, warm-white studio with a single precise cobalt optical instrument and a vermilion light thread. The lens separates the thread into a few crisp planes that become abstract workspace surfaces, then gathers it again. Use natural material detail and generous empty space. Sparse copy labels only the product chapters. The real interface remains available through links and the existing composer. Avoid old homepage composition, dark glass cards, borrowed artwork, invented metrics, and dense narration.

## Scroll chapters

| Scroll | Chapter | Fixed stage and film state | Visible copy | Assets / fallback |
| --- | --- | --- | --- | --- |
| 0–18% | Ask | Full-viewport canvas begins on a still, wide studio instrument; the lens eases into focus. | “Ask anything.” Existing prompt composer and concise product line. | Flow-generated source clip; first-frame poster; static still for reduced motion/no canvas. |
| 18–39% | Research | Camera moves past the lens. The red light separates into a thin source trail and transparent planes. | “Find the source.” One short line. | Same source sequence; static source-trail product illustration. |
| 39–60% | Notes | Planes settle into a layered page object with clearly readable paper geometry. | “Keep the useful bits.” One short line. | Same source sequence; static notes illustration. |
| 60–81% | Code | Planes align into a precise editor-like grid; camera tracks along the edge. No fake readable UI or claims. | “Make the next change.” One short line. | Same source sequence; static code illustration. |
| 81–100% | Open system | The fragments gather and the full instrument returns to the opening framing. | “A small workspace. Yours to inspect.” Existing source, self-host, Live, and Chat actions; concise FAQ if needed. | Same source sequence, accessible text, then existing footer. |

Scroll progress maps to the complete extracted frame sequence. Forward scroll advances, reverse scroll reverses. Keep the existing navigation and hamburger links usable over the pinned canvas. Navigation should point to the visible story chapters plus Chat, Live, self-hosting, FAQ, and GitHub. Keep the existing footer structure and product/project destinations.

## Implementation and fallback

- Extract the Flow clip to numbered WebP frames at a practical cadence and quality; record exact frame count and payload.
- Load the first frame, then timeline-spaced key frames, then the remainder. Draw with centered cover geometry and a DPR cap of 1.75.
- Use one canvas and one animation loop. Pause while the tab is hidden. No WebGL dependency is required for this film.
- Reduced-motion users see a static first frame and crossfades between semantic chapter states; phones keep a simple vertical chapter sequence.
- Keep headings, navigation, composer, actions, and footer in semantic HTML. Preserve the shared menu, theme, focus handling, and keyboard access.
- Use local assets only. The source clip and previews are illustrative. Do not add telemetry, benchmark, customer, or uptime claims.
