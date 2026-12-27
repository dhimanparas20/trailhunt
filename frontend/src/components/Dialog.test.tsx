import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { ConfirmDialog, Dialog } from "./ui";

function Two() {
  const [outer, setOuter] = useState(false);
  const [inner, setInner] = useState(false);
  return (
    <>
      <button onClick={() => setOuter(true)}>open</button>
      {outer ? (
        <Dialog title="Details" onClose={() => setOuter(false)}>
          <button onClick={() => setInner(true)}>delete</button>
        </Dialog>
      ) : null}
      <ConfirmDialog open={inner} title="Sure?" confirmLabel="Yes" onConfirm={() => {}} onCancel={() => setInner(false)} />
    </>
  );
}

describe("dialogs", () => {
  it("close one at a time with Escape and give the focus back", () => {
    render(<Two />);
    const opener = screen.getByText("open");
    opener.focus();
    fireEvent.click(opener);
    const details = screen.getByRole("dialog", { name: "Details" });
    expect(details.contains(document.activeElement)).toBe(true);
    expect(document.documentElement.style.overflow).toBe("hidden");

    fireEvent.click(screen.getByText("delete"));
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(screen.queryByText("Sure?")).toBeNull();
    expect(screen.getByRole("dialog", { name: "Details" })).toBeTruthy();

    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.activeElement).toBe(opener);
    expect(document.documentElement.style.overflow).toBe("");
  });
});
