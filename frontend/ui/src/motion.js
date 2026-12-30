// Shared motion tokens. CSS equivalents live at the top of index.css.
export const EASE_OUT = [0.2, 0.9, 0.2, 1]

export const PILL = { type: 'spring', stiffness: 520, damping: 42 }
export const PANEL = { type: 'spring', duration: 0.42, bounce: 0.12 }
export const SETTLE = { type: 'spring', duration: 0.55, bounce: 0 }
export const EXIT = { duration: 0.16, ease: EASE_OUT }

/** Resolves once an opening dialog has landed. Rendering a full panel before that drops frames. */
export const panelLanded = () => new Promise(resolve => setTimeout(resolve, 340))
