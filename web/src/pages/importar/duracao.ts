export function duracao(segundos: number): string {
  if (segundos < 90) return `${segundos} s`;
  const min = Math.round(segundos / 60);
  return min < 90 ? `${min} min` : `${(min / 60).toFixed(1).replace(".", ",")} h`;
}
