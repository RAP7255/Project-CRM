import { Analytics } from "@vercel/analytics/next";
import type { Metadata, Viewport } from "next";
import AppShell from "@/components/app-shell";
import { FeedbackProvider } from "@/components/ui/feedback";
import "./globals.css";

export const metadata: Metadata = {
  title: "Clarity CRM",
  description: "AI-powered customer relationship management",
  applicationName: "Clarity CRM",
};

export const viewport: Viewport = {
  themeColor: "#047857",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" data-theme="light" className="h-full antialiased" suppressHydrationWarning>
      <head>
        <script
          dangerouslySetInnerHTML={{
            __html: `(function(){try{var t=localStorage.getItem("clarity-theme");document.documentElement.setAttribute("data-theme",t==="dark"?"dark":"light")}catch(e){document.documentElement.setAttribute("data-theme","light")}})()`,
          }}
        />
      </head>
      <body className="min-h-full flex flex-col">
        <FeedbackProvider>
          <AppShell>{children}</AppShell>
        </FeedbackProvider>
        <Analytics />
      </body>
    </html>
  );
}
