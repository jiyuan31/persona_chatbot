import type { Metadata, Viewport } from "next";
import "@/styles/tokens.css";
import "@/styles/layout.css";
import { Providers } from "./providers";

export const metadata: Metadata = { title: "PersonaBot" };

// The on-screen keyboard shrinks the page instead of covering it, so the
// message box and pop-up forms stay above it (Android Chrome).
export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  interactiveWidget: "resizes-content",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" data-font-size="large" data-contrast="high">
      <body>
        <a className="skip-link" href="#main">
          Skip to main content
        </a>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
