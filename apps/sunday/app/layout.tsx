import type { Metadata, Viewport } from 'next';
import { Instrument_Sans } from 'next/font/google';
import './globals.css';

// Primary typeface (self-hosted by next/font at build time; no runtime request to Google). Indic scripts fall back to the
// system Noto fonts listed in tailwind.config.ts.
const sans = Instrument_Sans({ subsets: ['latin'], variable: '--font-sans', display: 'swap' });
import { AuthProvider } from '@/components/AuthProvider';
import { BRAND_LINE, PRODUCT_NAME } from '@/lib/brand';

export const metadata: Metadata = {
  title: BRAND_LINE,
  description: `${BRAND_LINE}: understands business activity and turns it into operations, decisions and intelligence (hackathon prototype).`,
  applicationName: PRODUCT_NAME,
};
export const viewport: Viewport = { width: 'device-width', initialScale: 1, themeColor: '#070a10' };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-IN" className={sans.variable}>
      <body className="font-sans text-fog-100 antialiased">
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
