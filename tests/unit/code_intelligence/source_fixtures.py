PYTHON_SOURCE = '''\
"""Payment processing."""
from dataclasses import dataclass


@dataclass
class Payment:
    amount: int

    class Status:
        PENDING = "pending"

        def label(self) -> str:
            return self.PENDING.title()


def make_processor(fee: int):
    def apply(payment: Payment) -> int:
        def round_up(value: float) -> int:
            return int(value) + 1

        return round_up(payment.amount * (1 + fee / 100))

    return apply


async def settle(payments: list[Payment]) -> int:
    return sum([p.amount async for p in stream(payments)])
'''

PYTHON_WITH_ERRORS = """\
def broken(:
    pass


def still_parsed(value):
    return [value, 2
"""

PYTHON_UNICODE = """\
café = "naïve ✓ 😀"


def grüße(名前: str) -> str:
    return f"こんにちは {名前}"
"""

JAVASCRIPT_SOURCE = """\
import { format } from "./format.js";

export class Cart {
  #items = [];

  add(item) {
    this.#items.push(item);
    return this;
  }

  total() {
    const sum = (acc, item) => acc + item.price;
    return format(this.#items.reduce(sum, 0));
  }
}
"""

JSX_SOURCE = """\
export function CartView({ items }) {
  return (
    <ul className="cart">
      {items.map((item) => (
        <li key={item.id}>{item.name}</li>
      ))}
    </ul>
  );
}
"""

TYPESCRIPT_SOURCE = """\
export interface Repository<T extends { id: string }> {
  find(id: string): Promise<T | undefined>;
}

export enum Status {
  Active = "active",
  Archived = "archived",
}

export class MemoryRepository<T extends { id: string }> implements Repository<T> {
  private readonly items = new Map<string, T>();

  async find(id: string): Promise<T | undefined> {
    return this.items.get(id);
  }
}

const legacy = <string>someValue;
"""

TSX_SOURCE = """\
type Props = { title: string; count?: number };

export const Badge = ({ title, count = 0 }: Props): JSX.Element => (
  <span title={title}>{count > 0 ? `${title} (${count})` : title}</span>
);
"""
