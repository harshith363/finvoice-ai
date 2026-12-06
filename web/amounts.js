function scaledQuantity(value) {
  if (!/^(?:\d+(?:\.\d{0,6})?|\.\d{1,6})$/.test(value)) return 0n;
  const [whole, fraction = ''] = value.split('.');
  return BigInt((whole || '0') + fraction.padEnd(6, '0'));
}

export function priceTotalPaise(quantity, unitPrice) {
  return (scaledQuantity(quantity) * scaledQuantity(unitPrice) + 5_000_000_000n) / 10_000_000_000n;
}
