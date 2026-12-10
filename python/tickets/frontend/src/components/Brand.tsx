import type { ReactNode } from 'react';

const LOGO =
  'https://dbos-blog-posts.s3.us-west-1.amazonaws.com/logos/white_logotype%2Bblack_bg_h1000px.png';

/** The DBOS logo, and the name of this area of the app */
export function Brand({ children }: { children: ReactNode }) {
  return (
    <div className="brand">
      <img src={LOGO} alt="DBOS" />
      <span>{children}</span>
    </div>
  );
}
