import type { Metadata, Viewport } from 'next';
import './globals.css';
import { AuthProvider } from '@/components/AuthProvider';
import { BRAND_LINE, PRODUCT_NAME } from '@/lib/brand';

export const metadata: Metadata = {
  title: BRAND_LINE,
  description: `${BRAND_LINE}: understands business activity and turns it into operations, decisions and intelligence (hackathon prototype).`,
  applicationName: PRODUCT_NAME,
};
export const viewport: Viewport = { width: 'device-width', initialScale: 1, themeColor: '#0b0d12' };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-IN">
      <body className="bg-ink-900 font-sans text-fog-100 antialiased">
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
