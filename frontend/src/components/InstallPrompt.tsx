/** "Install TrailHunt" on phones: one tap on Android, the Share menu steps on iPhone. */

import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { DotsThreeVertical, DownloadSimple, Export, Mountains, PlusSquare } from "@phosphor-icons/react";

import { chromeLink, installNow, installOffer, snoozeInstall, type Phone } from "../lib/install";
import { Button, Dialog } from "./ui";

export function InstallPrompt() {
  const admin = useLocation().pathname.startsWith("/admin");
  const [phone, setPhone] = useState<Phone | null>(null);
  const [manual, setManual] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void installOffer().then((offer) => {
      if (!cancelled) setPhone(offer);
    });
    // Installed from the browser's own menu while this is open.
    const installed = () => setPhone(null);
    window.addEventListener("appinstalled", installed);
    return () => {
      cancelled = true;
      window.removeEventListener("appinstalled", installed);
    };
  }, []);

  if (!phone || admin) return null;

  const close = () => {
    snoozeInstall(phone);
    setPhone(null);
  };
  const install = async () => {
    setBusy(true);
    const outcome = await installNow();
    setBusy(false);
    if (outcome === "unavailable") setManual(true);
    else close();
  };

  return (
    <Dialog title="Install TrailHunt" header={false} onClose={close}>
      <div className="flex items-center gap-3">
        <span aria-hidden="true" className="btn-primary flex size-12 shrink-0 items-center justify-center rounded-2xl">
          <Mountains size={26} weight="fill" />
        </span>
        <div className="min-w-0">
          <p className="text-lg font-bold text-ink">Install TrailHunt</p>
          <p className="text-sm text-ink-2">Opens like an app, and your packing list works without signal.</p>
        </div>
      </div>

      {phone === "ios" ? (
        <Steps>
          <Step icon={<Export size={20} />}>
            Tap <b>Share</b> in your browser
          </Step>
          <Step icon={<PlusSquare size={20} />}>
            Choose <b>Add to Home Screen</b>, then <b>Add</b>
          </Step>
        </Steps>
      ) : null}
      {phone === "android" && manual ? (
        <Steps>
          <Step icon={<DotsThreeVertical size={20} weight="bold" />}>
            Open your browser's <b>menu</b>
          </Step>
          <Step icon={<DownloadSimple size={20} />}>
            Tap <b>Install app</b> or <b>Add to Home screen</b>
          </Step>
        </Steps>
      ) : null}
      {phone.endsWith("-app") ? (
        <p className="mt-4 text-sm text-ink-2">
          {phone === "ios-app"
            ? "This app's browser can't install it. Open its menu, choose “Open in browser”, and you can install it from there."
            : "This app's browser can't install it. Open TrailHunt in Chrome first."}
        </p>
      ) : null}

      <div className="mt-5 flex gap-3">
        <Button full onClick={close}>
          {phone === "android" && !manual ? "Not now" : "Close"}
        </Button>
        {phone === "android" && !manual ? (
          <Button data-autofocus full variant="primary" busy={busy} onClick={() => void install()}>
            <DownloadSimple size={17} weight="bold" /> Install
          </Button>
        ) : null}
        {phone === "android-app" ? (
          <Button data-autofocus full variant="primary" onClick={() => window.location.assign(chromeLink())}>
            Open in Chrome
          </Button>
        ) : null}
      </div>
    </Dialog>
  );
}

function Steps({ children }: { children: React.ReactNode }) {
  return <ol className="mt-4 flex flex-col gap-2.5">{children}</ol>;
}

function Step({ icon, children }: { icon: React.ReactNode; children: React.ReactNode }) {
  return (
    <li className="well flex items-center gap-3 rounded-2xl px-4 py-3 text-sm text-ink">
      <span aria-hidden="true" className="shrink-0 text-accent">
        {icon}
      </span>
      <span>{children}</span>
    </li>
  );
}
