import { useTranslation } from "../i18n/language";
import { Link, Outlet } from "react-router-dom";
import Logo from "./Logo";
import UsageRing from "./UsageRing";
import { ChatProvider } from "./chat/ChatProvider";
import ChatWindow from "./chat/ChatWindow";
import SelectionMenu from "./chat/SelectionMenu";
import AppFrame from "./AppFrame";

export default function Layout() {
  const tr = useTranslation();
  return <ChatProvider>
    <AppFrame home={<Link to="/" aria-label={tr("FirmScope 首页")} className="shrink-0 transition-opacity hover:opacity-85 max-[350px]:[&_svg+span]:hidden">
              <Logo />
            </Link>} tools={<UsageRing />}
      overlay={<><SelectionMenu /><ChatWindow /></>}>
      <Outlet />
    </AppFrame>
  </ChatProvider>;
}
