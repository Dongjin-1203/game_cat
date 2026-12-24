// 처리방침 표. 넓은 화면은 표, 좁은 화면(768px 미만)은 가로 스크롤 대신 행마다 카드로 보여 준다.
// 숨긴 쪽은 display: none이라 화면 읽기 프로그램도 한 번만 읽는다.
import type { ReactNode } from "react";

import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

import { Panel } from "../layout";

export interface PolicyTableProps {
  /** 화면 읽기 프로그램용 표 이름. */
  caption: string;
  headers: readonly string[];
  /** 첫 칸은 행 제목이다. */
  rows: readonly { key: string; cells: readonly ReactNode[] }[];
}

export function PolicyTable({ caption, headers, rows }: PolicyTableProps) {
  return (
    <>
      <Panel className="max-md:hidden">
        <Table>
          <TableCaption className="sr-only">{caption}</TableCaption>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              {headers.map((header) => (
                <TableHead key={header} scope="col">
                  {header}
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((row) => (
              <TableRow key={row.key} className="hover:bg-transparent">
                {row.cells.map((cell, index) =>
                  index === 0 ? (
                    <th key={headers[index]} scope="row" className="min-w-28 p-3 text-left align-top text-label-1 font-bold">
                      {cell}
                    </th>
                  ) : (
                    <TableCell key={headers[index]} className="min-w-28 align-top whitespace-normal">
                      {cell}
                    </TableCell>
                  ),
                )}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Panel>

      <ul aria-label={caption} className="m-0 flex list-none flex-col gap-4 p-0 md:hidden">
        {rows.map((row) => (
          <Panel key={row.key} asChild className="p-4">
            <li>
              <dl className="m-0 flex flex-col gap-3 text-body-2">
                {row.cells.map((cell, index) => (
                  <div key={headers[index]}>
                    <dt className="text-label-2 text-muted-foreground">{headers[index]}</dt>
                    <dd className={index === 0 ? "m-0 font-bold" : "m-0"}>{cell}</dd>
                  </div>
                ))}
              </dl>
            </li>
          </Panel>
        ))}
      </ul>
    </>
  );
}
