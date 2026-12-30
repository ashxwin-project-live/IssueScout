import type { Metadata } from "next";
import "./globals.css";
import { Providers } from "./providers";
export const metadata: Metadata = { title: "IssueScout — Find your next contribution", description: "Discover meaningful open-source issues matched to your skills. Understand the work, save opportunities and track your contributions." };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) { return <html lang="en"><body><Providers>{children}</Providers></body></html>; }
