import React, { useState } from 'react'
import { HashRouter as Router, Routes, Route, Navigate } from 'react-router-dom'
import Sidebar from './components/Sidebar'
import TopBar from './components/TopBar'
import Dashboard from './pages/Dashboard'
import ErrorAnalyzer from './pages/ErrorAnalyzer'
import AutoFix from './pages/AutoFix'
import SystemInfo from './pages/SystemInfo'
import History from './pages/History'
import AIChat from './components/AIChat'
import { AppProvider } from './utils/AppContext'

export default function App() {
  const [chatOpen, setChatOpen] = useState(false)

  return (
    <AppProvider>
      <Router>
        {/* Scanline CRT effect overlay */}
        <div className="scanlines" />

        <div className="flex h-screen w-screen overflow-hidden bg-[#0A0C10] bg-grid">
          {/* Sidebar navigation */}
          <Sidebar onChatToggle={() => setChatOpen(v => !v)} chatOpen={chatOpen} />

          {/* Main content area */}
          <div className="flex flex-col flex-1 min-w-0 overflow-hidden">
            <TopBar />
            <main className="flex-1 overflow-y-auto overflow-x-hidden p-6">
              <Routes>
                <Route path="/" element={<Navigate to="/dashboard" replace />} />
                <Route path="/dashboard" element={<Dashboard />} />
                <Route path="/analyzer" element={<ErrorAnalyzer />} />
                <Route path="/autofix" element={<AutoFix />} />
                <Route path="/system" element={<SystemInfo />} />
                <Route path="/history" element={<History />} />
              </Routes>
            </main>
          </div>

          {/* AI Chat Panel */}
          {chatOpen && <AIChat onClose={() => setChatOpen(false)} />}
        </div>
      </Router>
    </AppProvider>
  )
}
