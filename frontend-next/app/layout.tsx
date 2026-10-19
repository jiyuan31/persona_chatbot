import type { Metadata } from "next";
import "@/styles/tokens.css";
import "@/styles/layout.css";
import { Providers } from "./providers";

export const metadata: Metadata = { title: "PersonaBot" };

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
