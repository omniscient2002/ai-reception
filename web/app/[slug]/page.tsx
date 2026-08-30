import { notFound } from "next/navigation";

import { SectionPlaceholder } from "@/features/placeholder/section-placeholder";

const known = new Set([
  "integrations",
  "phone-numbers",
  "team",
  "billing",
  "settings",
]);

export default async function Page({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  if (!known.has(slug)) notFound();
  return <SectionPlaceholder slug={slug} />;
}
