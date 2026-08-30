"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { motion, AnimatePresence } from "motion/react";
import { toast } from "sonner";
import {
  ArrowLeft,
  ArrowRight,
  CalendarDays,
  Check,
  ChevronRight,
  Mic,
  Play,
  Sparkles,
} from "lucide-react";

import { cn } from "@/lib/utils";
import { Brand } from "@/components/brand";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

const steps = [
  "Business",
  "Capabilities",
  "Knowledge",
  "Calendar",
  "Voice",
  "Test",
  "Go live",
];

const skillOptions = [
  "Answer questions",
  "Book appointments",
  "Reschedule",
  "Take messages",
  "Transfer calls",
  "Capture leads",
];

const voiceOptions = [
  { id: "aanya", name: "Aanya", desc: "Indian English — Female", tag: "Recommended" },
  { id: "arjun", name: "Arjun", desc: "Indian English — Male" },
  { id: "meera", name: "Meera", desc: "Hindi — Female" },
];

const businessTypes = ["Dental clinic", "Clinic / healthcare", "Salon & spa", "Other business"];

export function OnboardingPage() {
  const router = useRouter();
  const [step, setStep] = React.useState(0);
  const [businessName, setBusinessName] = React.useState("");
  const [businessType, setBusinessType] = React.useState("");
  const [skills, setSkills] = React.useState<string[]>(["Book appointments", "Answer questions"]);
  const [voice, setVoice] = React.useState("aanya");
  const [calendarConnected, setCalendarConnected] = React.useState(false);
  const [testing, setTesting] = React.useState(false);
  const [tested, setTested] = React.useState(false);

  const next = () => setStep((s) => Math.min(steps.length - 1, s + 1));
  const back = () => setStep((s) => Math.max(0, s - 1));

  const runTest = () => {
    setTesting(true);
    window.setTimeout(() => {
      setTesting(false);
      setTested(true);
    }, 1600);
  };

  const finish = () => {
    toast.success("Your receptionist is now live");
    router.push("/");
  };

  const toggleSkill = (s: string) =>
    setSkills((prev) => (prev.includes(s) ? prev.filter((x) => x !== s) : [...prev, s]));

  return (
    <div className="flex h-full flex-col">
      <div className="flex h-14 shrink-0 items-center justify-between border-b border-border bg-card/60 px-6">
        <Brand />
        <span className="text-[12px] text-muted-foreground">
          Step {step + 1} of {steps.length}
        </span>
      </div>

      <div className="flex flex-1 items-start justify-center overflow-y-auto px-6 py-10">
        <div className="w-full max-w-xl">
          <div className="mb-6 flex items-center gap-1">
            {steps.map((label, i) => (
              <div key={label} className="flex flex-1 flex-col items-center gap-1.5">
                <div
                  className={cn(
                    "flex size-6 items-center justify-center rounded-full text-[11px] font-semibold transition-colors",
                    i < step
                      ? "bg-success text-success-foreground"
                      : i === step
                        ? "bg-primary text-primary-foreground"
                        : "bg-secondary text-muted-foreground",
                  )}
                >
                  {i < step ? <Check className="size-3.5" /> : i + 1}
                </div>
                <span
                  className={cn(
                    "text-[10px] font-medium",
                    i === step ? "text-foreground" : "text-muted-foreground",
                  )}
                >
                  {label}
                </span>
              </div>
            ))}
          </div>

          <AnimatePresence mode="wait">
            <motion.div
              key={step}
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              transition={{ duration: 0.18 }}
            >
              <Card className="p-6">
                {step === 0 && (
                  <div>
                    <h1 className="text-xl font-semibold tracking-tight text-foreground">
                      Tell us about your business
                    </h1>
                    <p className="mt-1 text-[13px] text-muted-foreground">
                      Your receptionist will introduce your business to callers.
                    </p>
                    <div className="mt-5 space-y-4">
                      <div className="space-y-1.5">
                        <Label>Business name</Label>
                        <Input
                          placeholder="e.g. SmileCare Dental"
                          value={businessName}
                          onChange={(e) => setBusinessName(e.target.value)}
                        />
                      </div>
                      <div className="space-y-1.5">
                        <Label>What kind of business?</Label>
                        <div className="grid grid-cols-2 gap-2">
                          {businessTypes.map((t) => (
                            <button
                              key={t}
                              onClick={() => setBusinessType(t)}
                              className={cn(
                                "rounded-lg border px-3 py-2.5 text-left text-[13px] font-medium transition-colors",
                                businessType === t
                                  ? "border-primary/40 bg-primary/5 text-foreground"
                                  : "border-border text-muted-foreground hover:border-input",
                              )}
                            >
                              {t}
                            </button>
                          ))}
                        </div>
                      </div>
                    </div>
                  </div>
                )}

                {step === 1 && (
                  <div>
                    <h1 className="text-xl font-semibold tracking-tight text-foreground">
                      What should your receptionist do?
                    </h1>
                    <p className="mt-1 text-[13px] text-muted-foreground">
                      Pick the skills callers should be able to use.
                    </p>
                    <div className="mt-5 grid grid-cols-1 gap-2 sm:grid-cols-2">
                      {skillOptions.map((s) => {
                        const on = skills.includes(s);
                        return (
                          <button
                            key={s}
                            onClick={() => toggleSkill(s)}
                            className={cn(
                              "flex items-center gap-2 rounded-lg border px-3 py-2.5 text-left text-[13px] font-medium transition-colors",
                              on
                                ? "border-primary/40 bg-primary/5 text-foreground"
                                : "border-border text-muted-foreground hover:border-input",
                            )}
                          >
                            <span
                              className={cn(
                                "flex size-4 items-center justify-center rounded border",
                                on ? "border-primary bg-primary text-primary-foreground" : "border-input",
                              )}
                            >
                              {on && <Check className="size-3" />}
                            </span>
                            {s}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}

                {step === 2 && (
                  <div>
                    <h1 className="text-xl font-semibold tracking-tight text-foreground">
                      Add your knowledge
                    </h1>
                    <p className="mt-1 text-[13px] text-muted-foreground">
                      Give your receptionist a source to answer questions from. You can add more later.
                    </p>
                    <div className="mt-5 space-y-2">
                      <div className="space-y-1.5">
                        <Label>Website URL</Label>
                        <Input placeholder="https://yourbusiness.com" />
                      </div>
                      <div className="flex items-center gap-3 rounded-lg border border-dashed border-border p-3 text-[13px] text-muted-foreground">
                        <Sparkles className="size-4 text-primary" />
                        You can also upload a PDF, FAQ or paste text from the Knowledge page.
                      </div>
                    </div>
                  </div>
                )}

                {step === 3 && (
                  <div>
                    <h1 className="text-xl font-semibold tracking-tight text-foreground">
                      Connect your calendar
                    </h1>
                    <p className="mt-1 text-[13px] text-muted-foreground">
                      Your receptionist checks availability before booking.
                    </p>
                    <div className="mt-5">
                      <button
                        onClick={() => {
                          setCalendarConnected((v) => !v);
                          toast.success(calendarConnected ? "Calendar disconnected" : "Google Calendar connected");
                        }}
                        className={cn(
                          "flex w-full items-center gap-3 rounded-xl border p-4 text-left transition-colors",
                          calendarConnected
                            ? "border-success/40 bg-success/5"
                            : "border-border hover:border-input",
                        )}
                      >
                        <span className="flex size-10 items-center justify-center rounded-lg bg-secondary text-muted-foreground">
                          <CalendarDays className="size-5" />
                        </span>
                        <div className="flex-1">
                          <div className="text-[14px] font-semibold text-foreground">
                            Google Calendar
                          </div>
                          <div className="text-[12px] text-muted-foreground">
                            {calendarConnected ? "Connected" : "Not connected"}
                          </div>
                        </div>
                        <Badge variant={calendarConnected ? "success" : "muted"}>
                          {calendarConnected ? "Connected" : "Connect"}
                        </Badge>
                      </button>
                      <p className="mt-3 text-center text-[12px] text-muted-foreground">
                        Skip for now — you can connect later
                      </p>
                    </div>
                  </div>
                )}

                {step === 4 && (
                  <div>
                    <h1 className="text-xl font-semibold tracking-tight text-foreground">
                      Choose a voice
                    </h1>
                    <p className="mt-1 text-[13px] text-muted-foreground">
                      This is the voice your callers will hear.
                    </p>
                    <div className="mt-5 space-y-2">
                      {voiceOptions.map((v) => (
                        <button
                          key={v.id}
                          onClick={() => setVoice(v.id)}
                          className={cn(
                            "flex w-full items-center gap-3 rounded-xl border p-3.5 text-left transition-colors",
                            voice === v.id
                              ? "border-primary/40 bg-primary/5"
                              : "border-border hover:border-input",
                          )}
                        >
                          <span className="flex size-9 items-center justify-center rounded-full bg-secondary text-muted-foreground">
                            <Play className="size-4 translate-x-px" fill="currentColor" />
                          </span>
                          <div className="flex-1">
                            <div className="flex items-center gap-2 text-[14px] font-semibold text-foreground">
                              {v.name}
                              {v.tag && <Badge variant="secondary">{v.tag}</Badge>}
                            </div>
                            <div className="text-[12px] text-muted-foreground">{v.desc}</div>
                          </div>
                          {voice === v.id && <Check className="size-4 text-primary" />}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {step === 5 && (
                  <div>
                    <h1 className="text-xl font-semibold tracking-tight text-foreground">
                      Test your receptionist
                    </h1>
                    <p className="mt-1 text-[13px] text-muted-foreground">
                      Make a quick call to make sure everything sounds right.
                    </p>
                    <div className="mt-5 flex flex-col items-center rounded-xl border border-border bg-secondary/30 p-8">
                      <span className="flex size-14 items-center justify-center rounded-full bg-primary text-primary-foreground">
                        {testing ? (
                          <span className="size-3 animate-pulse-dot rounded-full bg-primary-foreground" />
                        ) : (
                          <Mic className="size-6" />
                        )}
                      </span>
                      <p className="mt-4 text-[14px] font-medium text-foreground">
                        {testing
                          ? "Testing in progress…"
                          : tested
                            ? "Test passed — 94 / 100"
                            : "Ready to test"}
                      </p>
                      {tested ? (
                        <Badge variant="success" className="mt-2">
                          Intent recognized · Booking completed
                        </Badge>
                      ) : (
                        <Button className="mt-4 gap-1.5" onClick={runTest} disabled={testing}>
                          <Play className="size-4" /> Start test
                        </Button>
                      )}
                    </div>
                  </div>
                )}

                {step === 6 && (
                  <div>
                    <h1 className="text-xl font-semibold tracking-tight text-foreground">
                      Your receptionist is ready
                    </h1>
                    <div className="mt-4 space-y-2">
                      {[
                        { label: "Business information added", ok: true },
                        { label: "Skills selected", ok: true },
                        { label: "Knowledge connected", ok: true },
                        { label: "Calendar connected", ok: calendarConnected },
                        { label: "Voice configured", ok: true },
                        { label: "Test completed", ok: tested },
                      ].map((row) => (
                        <div
                          key={row.label}
                          className="flex items-center gap-2 text-[13px] text-foreground"
                        >
                          <span
                            className={cn(
                              "flex size-4 items-center justify-center rounded-full",
                              row.ok ? "bg-success/10 text-success" : "bg-secondary text-muted-foreground",
                            )}
                          >
                            <Check className="size-3" />
                          </span>
                          {row.label}
                        </div>
                      ))}
                    </div>
                    <div className="mt-5 rounded-xl border border-primary/30 bg-primary/5 p-4 text-center">
                      <p className="text-[14px] font-semibold text-foreground">
                        Ready to receive calls
                      </p>
                    </div>
                  </div>
                )}
              </Card>
            </motion.div>
          </AnimatePresence>

          <div className="mt-5 flex items-center justify-between">
            <Button variant="ghost" onClick={back} disabled={step === 0} className="gap-1.5">
              <ArrowLeft className="size-4" /> Back
            </Button>
            {step < steps.length - 1 ? (
              <Button onClick={next} className="gap-1.5">
                Continue <ArrowRight className="size-4" />
              </Button>
            ) : (
              <Button onClick={finish} className="gap-1.5">
                Go live <ChevronRight className="size-4" />
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
