"""Original, fixed functional tasks for the local coding-model smoke benchmark."""

TASKS = [
    {
        "id": "normalize_records",
        "function": "normalize_records",
        "prompt": "Implement normalize_records(records) -> list[dict]. Each record is a dict with optional name, email, and active keys. Return new dictionaries with stripped name (missing/None becomes ''), lowercased stripped email (missing/None becomes ''), and active as a strict bool (only literal True is true). Ignore non-dict records. Do not mutate input. Cases: [{'name':' Ada ','email':' A@EXAMPLE.COM ','active':True}] -> [{'name':'Ada','email':'a@example.com','active':True}]; [{}] -> [{'name':'','email':'','active':False}]; [{'name':None,'email':None,'active':1}] -> [{'name':'','email':'','active':False}]; [None,{'name':' Grace','active':False}] -> [{'name':'Grace','email':'','active':False}]; [] -> []; [{'name':'  Lin  ','email':' X@Y ','active':True}] -> [{'name':'Lin','email':'x@y','active':True}].",
        "cases": [
            ([ [{"name":" Ada ","email":" A@EXAMPLE.COM ","active":True}] ], [{"name":"Ada","email":"a@example.com","active":True}]),
            ([ [{}] ], [{"name":"","email":"","active":False}]),
            ([ [{"name":None,"email":None,"active":1}] ], [{"name":"","email":"","active":False}]),
            ([ [None,{"name":" Grace","active":False}] ], [{"name":"Grace","email":"","active":False}]),
            ([ [] ], []),
            ([ [{"name":"  Lin  ","email":" X@Y ","active":True}] ], [{"name":"Lin","email":"x@y","active":True}]),
        ],
    },
    {
        "id":"merge_intervals", "function":"merge_intervals",
        "prompt":"Implement merge_intervals(intervals) -> list[list[int]]. Inputs are pairs of integer endpoints with start <= end. Sort and merge consecutive ranges when the next start is at most the current end plus 1. Return fresh two-item lists. Cases: [[1,3],[2,5],[8,9]] -> [[1,5],[8,9]]; [[5,5],[5,7]] -> [[5,7]]; [] -> []; [[4,6],[1,2]] -> [[1,2],[4,6]]; [[1,2],[3,4]] -> [[1,4]]; [[-3,-1],[-1,2]] -> [[-3,2]].",
        "cases":[([[ [1,3],[2,5],[8,9] ]],[[1,5],[8,9]]), ([[[5,5],[5,7]]],[[5,7]]), ([[]],[]), ([[[4,6],[1,2]]],[[1,2],[4,6]]), ([[[1,2],[3,4]]],[[1,4]]), ([[[-3,-1],[-1,2]]],[[-3,2]])]
    },
    {
        "id":"group_anagrams", "function":"group_anagrams",
        "prompt":"Implement group_anagrams(words) -> list[list[str]]. Group strings whose lowercase character multisets match. Preserve original spelling and input order within each group; order groups by first appearance. Cases: ['eat','Tea','tan','ate','nat','bat'] -> [['eat','Tea','ate'],['tan','nat'],['bat']]; [] -> []; ['A','a',''] -> [['A','a'],['']]; ['abc','bca','cab','xyz'] -> [['abc','bca','cab'],['xyz']]; ['ab','ba','AB','aa'] -> [['ab','ba','AB'],['aa']].",
        "cases":[([["eat","Tea","tan","ate","nat","bat"]],[["eat","Tea","ate"],["tan","nat"],["bat"]]), ([[]],[]), ([["A","a",""]],[["A","a"],[""]]), ([["abc","bca","cab","xyz"]],[["abc","bca","cab"],["xyz"]]), ([["ab","ba","AB","aa"]],[["ab","ba","AB"],["aa"]])]
    },
    {
        "id":"running_total", "function":"running_total",
        "prompt":"Implement running_total(values) -> list[int|float]. Return prefix sums, starting from zero implicitly. Inputs are numbers. Cases: [2,3,-1] -> [2,5,4]; [] -> []; [0,0] -> [0,0]; [-2,5,-4] -> [-2,3,-1]; [1.5,2] -> [1.5,3.5]; [7] -> [7].",
        "cases":[([[2,3,-1]],[2,5,4]), ([[]],[]), ([[0,0]],[0,0]), ([[-2,5,-4]],[-2,3,-1]), ([[1.5,2]],[1.5,3.5]), ([[7]],[7])]
    },
    {
        "id":"slugify", "function":"slugify",
        "prompt":"Implement slugify(text) -> str. Lowercase ASCII letters and digits; convert each run of other characters to one hyphen; remove leading/trailing hyphens. Cases: 'Hello, World!' -> 'hello-world'; '  Keep   Spaces  ' -> 'keep-spaces'; '' -> ''; 'A_B.C' -> 'a-b-c'; '---' -> ''; 'Version 2.0' -> 'version-2-0'; 'already-slug' -> 'already-slug'.",
        "cases":[(["Hello, World!"],"hello-world"), (["  Keep   Spaces  "],"keep-spaces"), ([""],""), (["A_B.C"],"a-b-c"), (["---"],""), (["Version 2.0"],"version-2-0"), (["already-slug"],"already-slug")]
    }
]
