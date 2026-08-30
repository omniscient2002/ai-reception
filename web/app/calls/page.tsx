import { Suspense } from "react";

import { CallsPage } from "@/features/calls/calls-page";

export default function Page() {
  return (
    <Suspense fallback={null}>
      <CallsPage />
    </Suspense>
  );
}
