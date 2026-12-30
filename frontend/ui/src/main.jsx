import React from 'react'
import ReactDOM from 'react-dom/client'
import { MotionConfig } from 'motion/react'
// These load every subset on demand. The latin-only files do not include the rupee sign.
import '@fontsource-variable/mona-sans/wdth.css'
import '@fontsource-variable/mona-sans/wdth-italic.css'
import App from './App.jsx'
import AuthGate from './AuthGate.jsx'
import './index.css'

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <MotionConfig reducedMotion="user">
      <AuthGate>
        {session => <App {...session} />}
      </AuthGate>
    </MotionConfig>
  </React.StrictMode>,
)
