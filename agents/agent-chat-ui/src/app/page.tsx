"use client";

import { RadioDashboard } from "@/components/radio-dashboard";
import { RadioAssistantChat } from "@/components/radio-assistant-chat";
import { StreamProvider } from "@/providers/Stream";
import { ThreadProvider } from "@/providers/Thread";
import { Toaster } from "@/components/ui/sonner";
import React, { useState } from "react";
import { Radio } from "lucide-react";

export default function RadioRadarPage(): React.ReactNode {
  const [suggestedPrompt, setSuggestedPrompt] = useState<string | null>(null);

  return (
    <div className="radio-app-shell">
      <header className="radio-app-header">
        <div className="radio-app-brand">
          <div
            className="radio-brand-mark"
            aria-hidden="true"
          >
            <Radio className="size-5" />
          </div>
          <div>
            <p className="radio-app-eyebrow">
              Radio operations · live monitoring
            </p>
            <h1>Radio Radar</h1>
          </div>
        </div>
        <div className="radio-app-caption">
          Monitoring audycji, alertów i transkrypcji
        </div>
      </header>

      <main className="radio-app-grid">
        <section
          className="radio-monitor-column"
          aria-label="Monitoring radia"
        >
          <RadioDashboard onSuggestedPrompt={setSuggestedPrompt} />
        </section>

        <aside
          className="radio-chat-panel"
          id="radio-chat"
        >
          <div className="radio-chat-heading">
            <div>
              <p className="radio-app-eyebrow">Asystent audycji</p>
              <h2>Czat i sterowanie ekranem</h2>
            </div>
            <span className="radio-chat-status">Agent</span>
          </div>
          <React.Suspense
            fallback={
              <div className="radio-chat-loading">Ładowanie czatu…</div>
            }
          >
            <Toaster />
            <ThreadProvider>
              <StreamProvider>
                <RadioAssistantChat
                  suggestedPrompt={suggestedPrompt}
                  onSuggestedPromptHandled={() => setSuggestedPrompt(null)}
                />
              </StreamProvider>
            </ThreadProvider>
          </React.Suspense>
        </aside>
      </main>
    </div>
  );
}
