# 제3자 고지 (apps/web)

## shadcn/ui

- 출처: https://github.com/shadcn-ui/ui (라이선스 원문: 저장소의 `LICENSE.md`)
- 가져온 방법: shadcn CLI(new-york 스타일)로 받은 뒤 game_cat 테마(B 캔디 아케이드)에 맞게 고쳤다.
- 가져온 컴포넌트 파일(`apps/web/src/components/ui/`):
  - `badge.tsx`
  - `button.tsx`
  - `card.tsx`
  - `dialog.tsx`
  - `input.tsx`
  - `label.tsx`
  - `skeleton.tsx`
  - `table.tsx`
- 도우미 `apps/web/src/lib/utils.ts`의 `cn`도 shadcn/ui 템플릿을 따랐다.

아래는 shadcn/ui 저장소 LICENSE 원문이다.

```text
MIT License

Copyright (c) 2023 shadcn

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
