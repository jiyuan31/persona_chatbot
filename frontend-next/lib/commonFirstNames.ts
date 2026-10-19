// Common given names (U.S. census-style list plus some widely used names
// from other languages). Used only to tell "Jane Smith" from "Central Park":
// a capitalized pair counts as a full name only when its first word is here,
// or when context makes it clear (see lib/disclosure.ts). Month names and
// everyday words that are also names (April, June, Joy, Hope…) are left out
// on purpose to avoid false alarms.
const NAMES = `
mary patricia linda barbara elizabeth jennifer maria susan margaret dorothy lisa nancy karen betty
helen sandra donna carol ruth sharon michelle laura sarah kimberly deborah jessica shirley cynthia
angela melissa brenda amy anna rebecca virginia kathleen pamela martha debra amanda stephanie
carolyn christine marie janet catherine frances ann joyce diane alice julie heather teresa doris
gloria evelyn jean cheryl mildred katherine joan ashley judith janice kelly nicole judy christina
kathy theresa beverly denise tammy irene jane lori rachel marilyn andrea kathryn louise sara anne
jacqueline wanda bonnie julia lois tina phyllis norma paula diana annie lillian emily robin peggy
gladys rita connie florence tracy edna tiffany carmen rosa cindy wendy victoria edith sherry
sylvia josephine thelma shannon sheila ethel ellen elaine marjorie carrie charlotte monica esther
pauline emma juanita anita rhonda hazel eva debbie leslie clara lucille joanne eleanor valerie
danielle megan alicia suzanne michele gail bertha darlene veronica jill erin geraldine lauren
cathy joann lorraine lynn sally regina erica beatrice dolores bernice audrey yvonne annette
samantha marion dana stacy ana renee ida vivian roberta brittany melanie loretta yolanda
jeanette laurie katie kristen vanessa alma sue elsie beth jeanne vicki carla tara rosemary eileen
terri gertrude lucy tonya ella stacey wilma gina kristin natalie agnes vera charlene bessie
delores melinda arlene maureen colleen allison tamara georgia constance lillie claudia jackie
marcia tanya nellie minnie marlene heidi glenda lydia viola courtney marian stella caroline dora
vickie mattie maxine irma mabel marsha myrtle lena christy deanna patsy hilda gwendolyn jennie
nora margie nina cassandra leah priscilla naomi carole olga dianne tracey leona jenny felicia
sonia miriam velma becky bobbie kristina toni ramona sherri erika katrina claire
james john robert michael william david richard charles joseph thomas christopher daniel paul
mark donald george kenneth steven edward brian ronald anthony kevin jason matthew gary timothy
jose larry jeffrey frank scott eric stephen andrew raymond gregory joshua jerry dennis walter
patrick peter harold douglas henry carl arthur ryan roger joe juan jack albert jonathan justin
terry gerald keith samuel ralph lawrence nicholas roy benjamin bruce brandon adam harry fred
wayne billy steve louis jeremy aaron randy howard eugene carlos russell bobby victor martin
ernest phillip todd jesse craig alan shawn clarence sean philip chris johnny earl jimmy antonio
danny bryan tony luis mike stanley leonard nathan dale manuel rodney curtis norman allen marvin
vincent glenn jeffery travis jeff chad jacob melvin alfred kyle francis bradley herbert
frederick joel edwin eddie ricky troy randall barry alexander bernard mario leroy francisco
marcus theodore clifford miguel oscar jim tom calvin alex jon ronnie bill lloyd tommy leon derek
warren darrell jerome floyd leo alvin tim wesley gordon greg jorge dustin pedro derrick dan lewis
zachary corey herman maurice vernon roberto clyde glen hector shane ricardo sam rick lester brent
ramon charlie tyler gilbert gene marc reginald ruben brett nathaniel rafael edgar milton raul ben
chester cecil duane franklin andre elmer brad gabriel ron mitchell roland arnold harvey jared
adrian karl cory claude erik darryl jamie neil christian javier fernando clinton ted mathew
tyrone darren lonnie lance cody julio kurt allan nelson clayton hugh dwayne dwight armando felix
jimmie everett ian wallace ken bob jaime casey alfredo alberto dave ivan sidney byron julian
isaac morris clifton willard daryl ross virgil andy marshall salvador perry kirk sergio seth kent
terrance rene eduardo terrence enrique freddie wade
wei ming mohammed muhammad ahmed ali fatima priya raj arjun anil sanjay hiroshi yuki kenji chen
hyun linh sofia lucia diego aisha omar yusuf kwame chinedu ngozi
`;

export const COMMON_FIRST_NAMES: ReadonlySet<string> = new Set(NAMES.split(/\s+/).filter(Boolean));
