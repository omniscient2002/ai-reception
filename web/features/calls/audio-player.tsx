"use client";

import * as React from "react";
import { Pause, Play, Volume2, VolumeX } from "lucide-react";

import { cn } from "@/lib/utils";
import { formatDurationShort } from "@/lib/format";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import type { usePlayback } from "./use-playback";

type Playback = ReturnType<typeof usePlayback>;

const SPEEDS = [0.75, 1, 1.25, 1.5, 2];

export function AudioPlayer({
  playback,
  waveform,
  onSeek,
}: {
  playback: Playback;
  waveform: number[];
  onSeek?: (ms: number) => void;
}) {
  const { playing, currentMs, rate, setRate, volume, setVolume, seek, toggle, totalMs } =
    playback;
  const containerRef = React.useRef<HTMLDivElement>(null);
  const progress = totalMs > 0 ? currentMs / totalMs : 0;
  const muted = volume === 0;

  const handleSeek = (e: React.MouseEvent<HTMLDivElement>) => {
    const rect = containerRef.current?.getBoundingClientRect();
    if (!rect) return;
    const ratio = (e.clientX - rect.left) / rect.width;
    const ms = Math.round(ratio * totalMs);
    seek(ms);
    onSeek?.(ms);
  };

  const toggleMute = () => {
    setVolume(muted ? 1 : 0);
  };

  return (
    <div className="select-none">
      <div
        ref={containerRef}
        onClick={handleSeek}
        className="group relative flex h-12 cursor-pointer items-center gap-[2px] overflow-hidden"
      >
        {waveform.map((amp, i) => {
          const pos = i / waveform.length;
          const played = pos <= progress;
          return (
            <span
              key={i}
              className={cn(
                "w-full rounded-full transition-colors duration-75",
                played ? "bg-primary/80" : "bg-muted-foreground/20 group-hover:bg-muted-foreground/30",
              )}
              style={{ height: `${Math.max(8, amp * 100)}%` }}
            />
          );
        })}
        <span
          className="absolute inset-y-0 w-px bg-foreground/60"
          style={{ left: `${progress * 100}%` }}
        />
      </div>

      <div className="mt-2 flex items-center gap-1.5">
        <button
          onClick={toggle}
          className="flex size-8 items-center justify-center rounded-full bg-primary text-primary-foreground shadow-sm transition-transform hover:scale-105 active:scale-95"
          aria-label={playing ? "Pause" : "Play"}
        >
          {playing ? (
            <Pause className="size-4" fill="currentColor" />
          ) : (
            <Play className="size-4 translate-x-px" fill="currentColor" />
          )}
        </button>

        <span className="ml-1 text-[12px] text-muted-foreground tnum">
          {formatDurationShort(currentMs / 1000)}{" "}
          <span className="text-muted-foreground/50">/</span>{" "}
          {formatDurationShort(totalMs / 1000)}
        </span>

        <div className="ml-auto flex items-center gap-1">
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button className="rounded-md px-1.5 py-1 text-[12px] font-medium text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground">
                {rate}×
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-24">
              <DropdownMenuRadioGroup
                value={String(rate)}
                onValueChange={(v) => setRate(Number(v))}
              >
                {SPEEDS.map((s) => (
                  <DropdownMenuRadioItem key={s} value={String(s)}>
                    {s}×
                  </DropdownMenuRadioItem>
                ))}
              </DropdownMenuRadioGroup>
            </DropdownMenuContent>
          </DropdownMenu>

          <button
            onClick={toggleMute}
            className="flex size-8 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
            aria-label={muted ? "Unmute" : "Mute"}
          >
            {muted ? <VolumeX className="size-4" /> : <Volume2 className="size-4" />}
          </button>
        </div>
      </div>
    </div>
  );
}
