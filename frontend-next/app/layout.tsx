import type { Metadata, Viewport } from "next";
import { Atkinson_Hyperlegible_Next } from "next/font/google";
import "@/styles/tokens.css";
import "@/styles/layout.css";
import { Providers } from "./providers";

// Designed by the Braille Institute for low-vision readers: letters that are
// easy to mistake (I l 1, O 0, b d) are drawn to differ. Self-hosted by Next
// at build time, so no request goes to Google when the page loads.
const sans = Atkinson_Hyperlegible_Next({
  subsets: ["latin"],
  variable: "--font-sans",
  display: "swap",
  // Next has no fallback metrics for this font yet and logs an error per
  // build without this; the system fonts in layout.css are the fallback.
  adjustFontFallback: false,
});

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
    <html lang="en" data-font-size="large" data-contrast="standard" className={sans.variable}>
      <body>
        <a className="skip-link" href="#main">
          Skip to main content
        </a>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
