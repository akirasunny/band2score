import "./style.css";

/** Serve the converter without remote fonts or other network assets. */
export default function Layout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><head><title>band2score</title></head><body>{children}</body></html>;
}
