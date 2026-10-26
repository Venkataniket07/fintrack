// Mirrors GET /api/people one-to-one.
export interface Person {
  id: number;
  name: string;
  count: number; // rows that name this person
}

export interface PeopleList {
  items: Person[];
}
