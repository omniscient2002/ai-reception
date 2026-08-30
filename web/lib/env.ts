import { z } from "zod";

const envSchema = z.object({
  NEXT_PUBLIC_ENV: z
    .enum(["development", "test", "staging", "production"])
    .default("development"),
  NEXT_PUBLIC_APP_URL: z.string().default("http://localhost:3000"),
  NEXT_PUBLIC_API_MODE: z.enum(["mock", "live"]).default("mock"),
});

const parsed = envSchema.parse({
  NEXT_PUBLIC_ENV: process.env.NEXT_PUBLIC_ENV,
  NEXT_PUBLIC_APP_URL: process.env.NEXT_PUBLIC_APP_URL,
  NEXT_PUBLIC_API_MODE: process.env.NEXT_PUBLIC_API_MODE,
});

export const env = {
  appEnv: parsed.NEXT_PUBLIC_ENV,
  appUrl: parsed.NEXT_PUBLIC_APP_URL,
  apiMode: parsed.NEXT_PUBLIC_API_MODE,
  isLive: parsed.NEXT_PUBLIC_API_MODE === "live",
  isProduction: parsed.NEXT_PUBLIC_ENV === "production",
};
