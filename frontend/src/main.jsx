import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import './design-polish.css'
import App from './App.jsx'
import './styles/dark-neutral.css'
import './theme-contrast.css'
import './styles/ui-polish.css'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)