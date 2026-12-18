// @vitest-environment jsdom
import { render, fireEvent } from "@testing-library/react";
import { test, expect, vi } from "vitest";
import { Venue } from "./Board";
import type { Line } from "./client";
test("Риск есть в строке, карточка открывается кнопкой", () => {
  const show = vi.fn();
  const row = render(
    <Venue
      line={{ id: "B1", name: "Б", warnings: ["Нет даты проверки"] } as Line}
      show={show}
    />,
  );
  expect(row.getByText("Нет даты проверки")).toBeTruthy();
  fireEvent.click(row.getByRole("button"));
  expect(show).toHaveBeenCalledOnce();
});
