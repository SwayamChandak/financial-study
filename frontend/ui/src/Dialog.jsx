import { useLayoutEffect, useRef } from 'react'
import { motion, useIsPresent, useReducedMotion } from 'motion/react'
import { CloseIcon } from './icons'
import { EXIT, PANEL } from './motion'

// Grow from the control that opened the dialog, so it is clear where it came from.
function originFrom(opener, dialog) {
  if (!opener || opener === document.body) return ''
  const from = opener.getBoundingClientRect()
  return `${from.left + from.width / 2 - dialog.offsetLeft}px ${from.top + from.height / 2 - dialog.offsetTop}px`
}

/** Modal dialog. Render it inside AnimatePresence so it can animate out before unmounting. */
export default function Dialog({ className = '', titleId, title, subtitle, closeLabel = 'Close', onClose, onBackdrop, header, footer, scrollRef, children }) {
  const ref = useRef(null)
  const opener = useRef(null)
  const isPresent = useIsPresent()
  const still = useReducedMotion()

  useLayoutEffect(() => {
    const dialog = ref.current
    opener.current ??= document.activeElement
    if (!dialog.open) dialog.showModal()
    dialog.style.transformOrigin = originFrom(opener.current, dialog)
    return () => {
      // Removing an open dialog from the page does not return focus by itself.
      const target = opener.current
      setTimeout(() => {
        if (!dialog.isConnected && target?.isConnected) target.focus({ preventScroll: true })
      }, 0)
    }
  }, [])

  return (
    <motion.dialog
      ref={ref}
      layoutRoot
      className={`dialog ${className}`}
      aria-labelledby={titleId}
      data-closing={isPresent ? undefined : ''}
      initial={still ? { opacity: 0 } : { opacity: 0, scale: 0.93, y: 10 }}
      animate={still ? { opacity: 1 } : { opacity: 1, scale: 1, y: 0 }}
      exit={still ? { opacity: 0, transition: EXIT } : { opacity: 0, scale: 0.97, y: 6, transition: EXIT }}
      transition={PANEL}
      onCancel={event => { event.preventDefault(); onClose() }}
      onClose={onClose}
      onClick={onBackdrop ? event => { if (event.target === ref.current) onBackdrop() } : undefined}
    >
      <div className="dialog-head">
        <div className="dialog-title">
          <h2 id={titleId}>{title}</h2>
          {subtitle && <p>{subtitle}</p>}
        </div>
        <button type="button" className="icon-only" onClick={onClose} aria-label={closeLabel}><CloseIcon /></button>
        {header}
      </div>
      <motion.div className="dialog-scroll" layoutScroll ref={scrollRef}>{children}</motion.div>
      {footer}
    </motion.dialog>
  )
}
