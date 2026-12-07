import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import './design-polish.css'
import App from './App.jsx'
import './styles/dark-neutral.css'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <App />
  </StrictMode>,
)